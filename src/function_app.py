import json
import logging
import os
import time
import random
import string
from typing import Dict, List, Any

import azure.functions as func
from openai import AzureOpenAI

# Azure AI Foundry imports
from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

app = func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)

# Constants for the Azure Blob Storage container, file, and blob path
_SNIPPET_NAME_PROPERTY_NAME = "snippetname"
_SNIPPET_PROPERTY_NAME = "snippet"
_BLOB_PATH = "snippets/{mcptoolargs." + _SNIPPET_NAME_PROPERTY_NAME + "}.json"

# === CONFIGURATION POUR PENSÉE SÉQUENTIELLE ===
CONFIG = {
    "MAX_SESSIONS": 1000,
    "SESSION_TIMEOUT": 3600000,  # 1 heure en millisecondes
    "DEFAULT_THOUGHTS": 5,
    "MAX_THOUGHTS": 20
}

# Stockage des sessions en mémoire
sessions: Dict[str, Any] = {}

# === CONFIGURATION AZURE AI FOUNDRY ===
AI_FOUNDRY_CONFIG = {
    "PROJECT_ENDPOINT": os.environ.get("PROJECT_ENDPOINT", ""),
    "MODEL_DEPLOYMENT_NAME": os.environ.get("MODEL_DEPLOYMENT_NAME"),
    "MCP_SERVER_URL": "",  # Sera configuré dynamiquement
    "MCP_SERVER_LABEL": "remote-mcp-server",
    # Configuration de l'agent permanent
    "PERMANENT_AGENT_ID": os.environ.get("PERMANENT_AGENT_ID", ""),
    "PERMANENT_AGENT_CONFIG_FILE": "permanent_agent_config.json"
}

# Stockage des agents et threads en mémoire (pour le développement local)
agents_storage: Dict[str, Any] = {}
threads_storage: Dict[str, Any] = {}
messages_storage: Dict[str, List[Any]] = {}

# Configuration de l'agent permanent (chargée au démarrage)
permanent_agent_config: Dict[str, Any] = {}


class ToolProperty:
    def __init__(self, property_name: str, property_type: str, description: str):
        self.propertyName = property_name
        self.propertyType = property_type
        self.description = description

    def to_dict(self):
        return {
            "propertyName": self.propertyName,
            "propertyType": self.propertyType,
            "description": self.description,
        }


# Define the tool properties using the ToolProperty class
tool_properties_save_snippets_object = [
    ToolProperty(_SNIPPET_NAME_PROPERTY_NAME,
                 "string", "The name of the snippet."),
    ToolProperty(_SNIPPET_PROPERTY_NAME, "string",
                 "The content of the snippet."),
]

tool_properties_get_snippets_object = [ToolProperty(
    _SNIPPET_NAME_PROPERTY_NAME, "string", "The name of the snippet.")]

# Convert the tool properties to JSON
tool_properties_save_snippets_json = json.dumps(
    [prop.to_dict() for prop in tool_properties_save_snippets_object])
tool_properties_get_snippets_json = json.dumps(
    [prop.to_dict() for prop in tool_properties_get_snippets_object])

# === TOOL PROPERTIES POUR PENSÉE SÉQUENTIELLE ===
tool_properties_build_prompt_json = json.dumps([
    {
        "propertyName": "stage",
        "propertyType": "string",
        "description": "Étape: initial, intermediate, ou final"
    },
    {
        "propertyName": "question",
        "propertyType": "string",
        "description": "La question à analyser"
    },
    {
        "propertyName": "thoughts",
        "propertyType": "string",
        "description": "Liste des pensées précédentes (JSON string)"
    },
    {
        "propertyName": "step",
        "propertyType": "number",
        "description": "Numéro de l'étape courante"
    },
    {
        "propertyName": "totalThoughts",
        "propertyType": "number",
        "description": "Nombre total d'étapes"
    }
])

tool_properties_sequential_thinking_json = json.dumps([
    {
        "propertyName": "question",
        "propertyType": "string",
        "description": "Question à analyser"
    },
    {
        "propertyName": "estimatedThoughts",
        "propertyType": "number",
        "description": "Nombre d'étapes (défaut: 5, max: 20)"
    }
])

# === FONCTIONS UTILITAIRES POUR PENSÉE SÉQUENTIELLE ===


def get_azure_openai_client():
    """Crée et retourne un client Azure OpenAI configuré."""
    return AzureOpenAI(
        api_key=os.environ.get("AZURE_OPENAI_API_KEY"),
        azure_endpoint=os.environ.get("AZURE_OPENAI_ENDPOINT"),
        api_version=os.environ.get(
            "AZURE_OPENAI_API_VERSION", "2025-01-01-preview")
    )


def check_azure_openai_config():
    """Vérifie la configuration Azure OpenAI."""
    required_vars = ["AZURE_OPENAI_API_KEY",
                     "AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_DEPLOYMENT_NAME"]
    missing = [var for var in required_vars if not os.environ.get(var)]
    if missing:
        return False, f"Variables manquantes: {', '.join(missing)}"
    return True, "Configuration OK"


def generate_session_id():
    """Génère un ID de session unique."""
    timestamp = int(time.time() * 1000)
    random_str = ''.join(random.choices(
        string.ascii_lowercase + string.digits, k=9))
    return f"thinking_{timestamp}_{random_str}"


def build_prompt_logic(stage: str, question: str, thoughts: List[str], step: int, total_thoughts: int) -> str:
    """Logique de construction des prompts (portage de prompt.js)."""
    if stage == 'initial':
        return f"{question} (étape 1/{total_thoughts}) Fournis ta pensée et ton raisonnement."
    elif stage == 'intermediate':
        thoughts_text = '\n'.join(thoughts)
        return f"{question}\n{thoughts_text}\n(étape {step}/{total_thoughts}) Fournis ta pensée et ton raisonnement."
    elif stage == 'final':
        thoughts_text = '\n'.join(thoughts)
        return f"{question}\n{thoughts_text}\nDonne ta conclusion finale"
    else:
        raise ValueError('Type de prompt inconnu')


def process_orchestrated_thinking_sync(question: str, estimated_thoughts: int, context):
    """Version synchrone de la fonction principale orchestrée."""
    session_id = generate_session_id()
    session = {
        "sessionId": session_id,
        "question": question,
        "thinkingProcess": [],
        "isComplete": False,
        "createdAt": int(time.time() * 1000),
        "lastUpdated": int(time.time() * 1000),
        "totalThoughts": min(estimated_thoughts, CONFIG["MAX_THOUGHTS"]),
        "finalAnswer": ""
    }

    sessions[session_id] = session

    try:
        # Générer les pensées via Azure OpenAI (version synchrone)
        generation_result = generate_sequential_thoughts_sync(
            question, session["totalThoughts"], context)

        if not generation_result["success"]:
            return generation_result

        thinking_process = generation_result["thinkingProcess"]
        final_answer = generation_result["finalAnswer"]

        # Ajouter chaque étape à la session
        for i, step_data in enumerate(thinking_process):
            session_step = {
                "step": step_data["step"],
                "thought": step_data["thought"],
                "reasoning": step_data["reasoning"],
                "timestamp": step_data["timestamp"],
                "nextThoughtNeeded": i < len(thinking_process) - 1,
                "isRevision": False
            }
            session["thinkingProcess"].append(session_step)
            session["lastUpdated"] = int(time.time() * 1000)

        session["finalAnswer"] = final_answer
        session["isComplete"] = True

        # Format de retour optimisé pour MCP
        thinking_process_text = '\n\n'.join([
            f"{t['step']}. {t['thought']}\nRaisonnement: {t['reasoning']}"
            for t in session["thinkingProcess"]
        ])

        return {
            "success": True,
            "sessionId": session_id,
            "question": question,
            "metadata": {
                "totalSteps": len(session["thinkingProcess"]),
                "aiGenerated": True,
                "processingTime": int(time.time() * 1000) - session["createdAt"]
            },
            "thinkingProcess": session["thinkingProcess"],
            "thinkingProcessText": thinking_process_text,
            "finalAnswer": final_answer
        }

    except Exception as error:
        logging.error(f"❌ Erreur analyse sync: {error}")
        return {
            "success": False,
            "error": "Erreur interne du processus de pensée séquentielle",
            "details": str(error)
        }


def generate_sequential_thoughts_sync(question: str, total_thoughts: int, context):
    """Version synchrone de la génération des pensées séquentielles."""
    # Vérification de la configuration Azure OpenAI
    config_ok, config_msg = check_azure_openai_config()
    if not config_ok:
        return {
            "success": False,
            "error": "Azure OpenAI unavailable",
            "details": config_msg
        }

    thinking_process = []
    context_thoughts = []

    try:
        client = get_azure_openai_client()
        deployment_name = os.environ.get("AZURE_OPENAI_DEPLOYMENT_NAME")

        for i in range(total_thoughts):
            stage = 'initial' if i == 0 else 'intermediate'
            user_prompt = build_prompt_logic(
                stage, question, context_thoughts, i + 1, total_thoughts)

            try:
                messages = [
                    {
                        "role": "system",
                        "content": "Tu es un expert en pensée séquentielle. Réponds en JSON avec les clés 'thought' et 'reasoning'."
                    }
                ]

                if context_thoughts:
                    messages.append({
                        "role": "assistant",
                        "content": '\n'.join([f"{idx + 1}. {t}" for idx, t in enumerate(context_thoughts)])
                    })

                messages.append({
                    "role": "user",
                    "content": user_prompt
                })

                response = client.chat.completions.create(
                    model=deployment_name,
                    messages=messages,
                    max_tokens=2000,
                    temperature=0.7
                )

                content = response.choices[0].message.content.strip()
                if not content:
                    raise Exception('Réponse vide')

                # Nettoyage de la réponse
                clean_content = content
                if content.startswith('```json') and content.endswith('```'):
                    clean_content = content[7:-3].strip()
                elif content.startswith('```') and content.endswith('```'):
                    clean_content = content[3:-3].strip()

                try:
                    parsed = json.loads(clean_content)
                except json.JSONDecodeError as err:
                    logging.error(f"❌ JSON Parse Error (step {i + 1}): {err}")
                    logging.error(
                        f"❌ Raw content that failed to parse: {clean_content}")
                    raise Exception('Réponse JSON invalide')

                if not parsed.get('thought') or not parsed.get('reasoning'):
                    raise Exception('Champs manquants dans la réponse')

                timestamp = int(time.time() * 1000)
                thinking_process.append({
                    "step": i + 1,
                    "thought": parsed['thought'],
                    "reasoning": parsed['reasoning'],
                    "timestamp": timestamp
                })

                context_thoughts.append(parsed['thought'])

            except Exception as error:
                logging.error(
                    f"❌ Erreur Azure OpenAI à l'étape {i + 1}: {error}")
                return {
                    "success": False,
                    "error": "Azure OpenAI unavailable",
                    "details": str(error)
                }

        # Génération de la conclusion finale
        try:
            final_prompt = build_prompt_logic(
                'final', question, context_thoughts, total_thoughts, total_thoughts)
            final_messages = [
                {
                    "role": "system",
                    "content": "Tu es un expert en pensée séquentielle. Réponds avec une seule pensée concise."
                }
            ]

            if context_thoughts:
                final_messages.append({
                    "role": "assistant",
                    "content": '\n'.join([f"{idx + 1}. {t}" for idx, t in enumerate(context_thoughts)])
                })

            final_messages.append({
                "role": "user",
                "content": final_prompt
            })

            response = client.chat.completions.create(
                model=deployment_name,
                messages=final_messages,
                max_tokens=2000,
                temperature=0.7
            )

            final_answer = response.choices[0].message.content.strip()
            if not final_answer:
                raise Exception('Réponse vide')

        except Exception as error:
            logging.error(
                f"❌ Erreur Azure OpenAI pour la conclusion finale: {error}")
            return {
                "success": False,
                "error": "Azure OpenAI unavailable",
                "details": str(error)
            }

        return {
            "success": True,
            "thinkingProcess": thinking_process,
            "finalAnswer": final_answer
        }

    except Exception as error:
        logging.error(f"❌ Erreur générale: {error}")
        return {
            "success": False,
            "error": "Azure OpenAI unavailable",
            "details": str(error)
        }


@app.generic_trigger(
    arg_name="context",
    type="mcpToolTrigger",
    toolName="build_prompt",
    description="Construit un prompt pour la pensée séquentielle selon l'étape",
    toolProperties=tool_properties_build_prompt_json,
)
def build_prompt(context) -> str:
    """
    Construit un prompt pour la pensée séquentielle selon l'étape (portage de prompt.js).

    Args:
        context: Le contexte du trigger MCP contenant les arguments.

    Returns:
        str: Le prompt construit ou un message d'erreur.
    """
    try:
        # Récupérer les arguments depuis le contexte MCP
        content = json.loads(context)
        arguments = content["arguments"]

        stage = arguments.get("stage")
        question = arguments.get("question")
        thoughts_raw = arguments.get("thoughts", [])
        step = arguments.get("step", 1)
        total_thoughts = arguments.get("totalThoughts", 5)

        # Validation des paramètres
        if not stage:
            return "Erreur: Le paramètre 'stage' est requis"
        if not question:
            return "Erreur: Le paramètre 'question' est requis"

        # Conversion des thoughts si c'est une string JSON
        if isinstance(thoughts_raw, str):
            try:
                thoughts = json.loads(thoughts_raw)
            except json.JSONDecodeError:
                thoughts = [thoughts_raw]  # Traiter comme une pensée unique
        elif isinstance(thoughts_raw, list):
            thoughts = thoughts_raw
        else:
            thoughts = []

        # Appel de la logique de construction du prompt
        prompt = build_prompt_logic(
            stage, question, thoughts, step, total_thoughts)

        return prompt

    except json.JSONDecodeError as e:
        logging.error(f"Erreur JSON dans build_prompt: {e}")
        return f"Erreur: Format JSON invalide - {str(e)}"
    except ValueError as e:
        logging.error(f"Erreur de valeur dans build_prompt: {e}")
        return f"Erreur: {str(e)}"
    except Exception as e:
        logging.error(f"Erreur inattendue dans build_prompt: {e}")
        return f"Erreur inattendue: {str(e)}"


@app.generic_trigger(
    arg_name="context",
    type="mcpToolTrigger",
    toolName="sequential_thinking",
    description="Analyse une question en plusieurs étapes avec Azure OpenAI",
    toolProperties=tool_properties_sequential_thinking_json,
)
def sequential_thinking(context) -> str:
    """
    Analyse séquentielle avec Azure OpenAI (portage de sequentialthinking.js).

    Args:
        context: Le contexte du trigger MCP contenant les arguments.

    Returns:
        str: Le résultat de l'analyse ou un message d'erreur.
    """
    try:
        # Récupérer les arguments depuis le contexte MCP
        content = json.loads(context)
        arguments = content["arguments"]

        question = arguments.get("question")
        estimated_thoughts = arguments.get(
            "estimatedThoughts", CONFIG["DEFAULT_THOUGHTS"])

        # Validation des paramètres
        if not question:
            return json.dumps({
                "success": False,
                "error": "Question manquante",
                "details": "Le paramètre 'question' est requis"
            })

        # Validation du nombre d'étapes
        if estimated_thoughts > CONFIG["MAX_THOUGHTS"]:
            estimated_thoughts = CONFIG["MAX_THOUGHTS"]
        elif estimated_thoughts < 1:
            estimated_thoughts = CONFIG["DEFAULT_THOUGHTS"]

        # Vérification de la configuration Azure OpenAI
        config_ok, config_msg = check_azure_openai_config()
        if not config_ok:
            return json.dumps({
                "success": False,
                "error": "Azure OpenAI unavailable",
                "details": config_msg,
                "fallbackMessage": "Azure OpenAI non disponible - l'outil de pensée séquentielle nécessite une configuration Azure OpenAI valide"
            })

        # Traitement orchestré avec Azure OpenAI (version synchrone)
        try:
            result = process_orchestrated_thinking_sync(
                question, estimated_thoughts, logging)

            if not result["success"]:
                return json.dumps(result)

            # Succès - format MCP optimisé
            return json.dumps({
                "success": True,
                "sessionId": result["sessionId"],
                "question": result["question"],
                "metadata": result["metadata"],
                "thinkingProcess": result["thinkingProcess"],
                "finalAnswer": result["finalAnswer"],
                "summary": f"✅ Analyse séquentielle terminée en {result['metadata']['totalSteps']} étapes.\n\n**Question:** {result['question']}\n\n**Processus de pensée:**\n{result['thinkingProcessText']}\n\n**Conclusion finale:**\n{result['finalAnswer']}"
            })

        except Exception as e:
            logging.error(f"❌ Erreur lors du traitement orchestré: {e}")
            return json.dumps({
                "success": False,
                "error": "Erreur lors du traitement Azure OpenAI",
                "details": str(e)
            })

    except json.JSONDecodeError as e:
        logging.error(f"Erreur JSON dans sequential_thinking: {e}")
        return json.dumps({
            "success": False,
            "error": "Format JSON invalide",
            "details": str(e)
        })
    except Exception as e:
        logging.error(f"Erreur inattendue dans sequential_thinking: {e}")
        return json.dumps({
            "success": False,
            "error": "Erreur interne du processus de pensée séquentielle",
            "details": str(e)
        })


# === AZURE AI FOUNDRY FUNCTIONS ===

class McpToolManager:
    """Gestionnaire pour les outils MCP et leur configuration"""
    
    @staticmethod
    def get_mcp_server_url(req: func.HttpRequest) -> str:
        """Construire l'URL du serveur MCP basée sur la requête actuelle"""
        # En local: http://localhost:7071/runtime/webhooks/mcp/sse
        # En prod: https://<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse
        host = req.headers.get('host', 'localhost:7071')
        scheme = 'https' if 'azurewebsites.net' in host else 'http'
        return f"{scheme}://{host}/runtime/webhooks/mcp/sse"
    
    @staticmethod
    def get_available_tools() -> List[str]:
        """Retourner la liste des outils MCP disponibles"""
        return [
            "build_prompt",
            "sequential_thinking"
        ]
    
    @staticmethod
    def create_mcp_tool_definition(server_url: str, allowed_tools: List[str] = None) -> Dict[str, Any]:
        """Créer la définition d'outil MCP pour Azure AI Foundry"""
        if allowed_tools is None:
            allowed_tools = McpToolManager.get_available_tools()
            
        return {
            "type": "mcp",
            "server_label": AI_FOUNDRY_CONFIG["MCP_SERVER_LABEL"],
            "server_url": server_url,
            "allowed_tools": allowed_tools
        }


def load_permanent_agent_config():
    """Charger la configuration de l'agent permanent au démarrage"""
    global permanent_agent_config
    
    # Priorité 1: Variable d'environnement
    agent_id = AI_FOUNDRY_CONFIG["PERMANENT_AGENT_ID"]
    if agent_id:
        permanent_agent_config = {
            "agent_id": agent_id,
            "name": "production-agent-from-env",
            "source": "environment_variable"
        }
        logging.info(f"Agent permanent chargé depuis les variables d'environnement: {agent_id}")
        return
    
    # Priorité 2: Fichier de configuration
    config_file = AI_FOUNDRY_CONFIG["PERMANENT_AGENT_CONFIG_FILE"]
    try:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
            if config.get("setup_completed") and config.get("agent_id"):
                permanent_agent_config = config
                permanent_agent_config["source"] = "config_file"
                logging.info(f"Agent permanent chargé depuis le fichier: {config['agent_id']}")
                return
    except FileNotFoundError:
        logging.warning(f"Fichier de configuration d'agent permanent non trouvé: {config_file}")
    except json.JSONDecodeError:
        logging.error(f"Fichier de configuration d'agent permanent corrompu: {config_file}")
    
    logging.warning("Aucun agent permanent configuré. Utilisation du mode création dynamique.")


def get_permanent_agent_id() -> str:
    """Obtenir l'ID de l'agent permanent"""
    if not permanent_agent_config:
        load_permanent_agent_config()
    
    agent_id = permanent_agent_config.get("agent_id")
    if not agent_id:
        raise ValueError(
            "Aucun agent permanent configuré. "
            "Exécutez le script setup_permanent_agent.py ou configurez PERMANENT_AGENT_ID"
        )
    
    return agent_id


def get_ai_project_client() -> AIProjectClient:
    """Initialiser le client Azure AI Project"""
    endpoint = AI_FOUNDRY_CONFIG["PROJECT_ENDPOINT"]
    if not endpoint:
        raise ValueError("PROJECT_ENDPOINT n'est pas configuré dans les variables d'environnement")
    
    # Utiliser ClientSecretCredential si les variables sont définies
    client_id = os.getenv("AZURE_CLIENT_ID")
    client_secret = os.getenv("AZURE_CLIENT_SECRET") 
    tenant_id = os.getenv("AZURE_TENANT_ID")
    
    if client_id and client_secret and tenant_id:
        from azure.identity import ClientSecretCredential
        credential = ClientSecretCredential(
            tenant_id=tenant_id,
            client_id=client_id,
            client_secret=client_secret
        )
        logging.info(f"Utilisation de ClientSecretCredential avec client_id: {client_id}")
    else:
        credential = DefaultAzureCredential()
        logging.info("Utilisation de DefaultAzureCredential")
    
    return AIProjectClient(
        endpoint=endpoint,
        credential=credential
    )


# Charger la configuration de l'agent permanent au démarrage du module
load_permanent_agent_config()


@app.route(route="create-agent", methods=["POST"])
def create_agent(req: func.HttpRequest) -> func.HttpResponse:
    """Créer un nouvel agent Azure AI Foundry avec outils MCP"""
    logging.info("Création d'un nouvel agent Azure AI Foundry")
    
    try:
        # Parser les paramètres de la requête
        req_body = req.get_json()
        if not req_body:
            return func.HttpResponse(
                json.dumps({"error": "Corps de requête JSON requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        agent_name = req_body.get("name", "agent-mcp")
        instructions = req_body.get("instructions", 
            "Vous êtes un agent utile qui peut utiliser les outils MCP pour assister les utilisateurs. "
            "Utilisez les outils fournis et votre base de connaissances pour répondre au mieux aux requêtes clients.")
        allowed_tools = req_body.get("allowed_tools", McpToolManager.get_available_tools())
        
        # Construire l'URL du serveur MCP
        mcp_server_url = McpToolManager.get_mcp_server_url(req)
        
        # Créer la définition d'outil MCP
        mcp_tool_def = McpToolManager.create_mcp_tool_definition(mcp_server_url, allowed_tools)
        
        # Simuler la création d'agent (en développement local)
        # En production, utiliser le vrai client Azure AI Foundry
        if AI_FOUNDRY_CONFIG["PROJECT_ENDPOINT"]:
            try:
                project_client = get_ai_project_client()
                with project_client:
                    agents_client = project_client.agents
                    
                    agent = agents_client.create_agent(
                        model=AI_FOUNDRY_CONFIG["MODEL_DEPLOYMENT_NAME"],
                        name=agent_name,
                        instructions=instructions,
                        tools=[mcp_tool_def]
                    )
                    
                    agent_id = agent.id
                    logging.info(f"Agent créé avec succès: {agent_id}")
                    
            except Exception as e:
                logging.warning(f"Échec de création d'agent via Azure AI Foundry: {e}")
                # Fallback vers le stockage local pour le développement
                agent_id = f"agent_{int(time.time())}_{random.randint(1000, 9999)}"
        else:
            # Mode développement local
            agent_id = f"agent_{int(time.time())}_{random.randint(1000, 9999)}"
        
        # Stocker localement pour le développement
        agent_data = {
            "id": agent_id,
            "name": agent_name,
            "instructions": instructions,
            "tools": [mcp_tool_def],
            "mcp_server_url": mcp_server_url,
            "allowed_tools": allowed_tools,
            "created_at": time.time()
        }
        agents_storage[agent_id] = agent_data
        
        return func.HttpResponse(
            json.dumps({
                "success": True,
                "agent_id": agent_id,
                "name": agent_name,
                "mcp_server_url": mcp_server_url,
                "allowed_tools": allowed_tools
            }),
            status_code=201,
            mimetype="application/json"
        )
        
    except Exception as e:
        logging.error(f"Erreur lors de la création de l'agent: {e}")
        return func.HttpResponse(
            json.dumps({
                "error": "Erreur lors de la création de l'agent",
                "details": str(e)
            }),
            status_code=500,
            mimetype="application/json"
        )


@app.route(route="create-thread", methods=["POST"])
def create_thread(req: func.HttpRequest) -> func.HttpResponse:
    """Créer un nouveau thread de conversation"""
    logging.info("Création d'un nouveau thread")
    
    try:
        # Simuler la création de thread
        thread_id = f"thread_{int(time.time())}_{random.randint(1000, 9999)}"
        
        if AI_FOUNDRY_CONFIG["PROJECT_ENDPOINT"]:
            try:
                project_client = get_ai_project_client()
                with project_client:
                    agents_client = project_client.agents
                    thread = agents_client.threads.create()
                    thread_id = thread.id
                    logging.info(f"Thread créé via Azure AI Foundry: {thread_id}")
                    
            except Exception as e:
                logging.warning(f"Échec de création de thread via Azure AI Foundry: {e}")
                # Utiliser l'ID généré localement
        
        # Stocker localement
        thread_data = {
            "id": thread_id,
            "created_at": time.time(),
            "messages": []
        }
        threads_storage[thread_id] = thread_data
        messages_storage[thread_id] = []
        
        return func.HttpResponse(
            json.dumps({
                "success": True,
                "thread_id": thread_id
            }),
            status_code=201,
            mimetype="application/json"
        )
        
    except Exception as e:
        logging.error(f"Erreur lors de la création du thread: {e}")
        return func.HttpResponse(
            json.dumps({
                "error": "Erreur lors de la création du thread",
                "details": str(e)
            }),
            status_code=500,
            mimetype="application/json"
        )


@app.route(route="send-message", methods=["POST"])
def send_message(req: func.HttpRequest) -> func.HttpResponse:
    """Envoyer un message dans un thread"""
    logging.info("Envoi d'un message")
    
    try:
        req_body = req.get_json()
        if not req_body:
            return func.HttpResponse(
                json.dumps({"error": "Corps de requête JSON requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        thread_id = req_body.get("thread_id")
        message_content = req_body.get("message")
        role = req_body.get("role", "user")
        
        if not thread_id or not message_content:
            return func.HttpResponse(
                json.dumps({"error": "thread_id et message sont requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        # Vérifier que le thread existe
        if thread_id not in threads_storage:
            return func.HttpResponse(
                json.dumps({"error": f"Thread {thread_id} non trouvé"}),
                status_code=404,
                mimetype="application/json"
            )
        
        # Créer le message
        message_id = f"msg_{int(time.time())}_{random.randint(1000, 9999)}"
        message_data = {
            "id": message_id,
            "thread_id": thread_id,
            "role": role,
            "content": message_content,
            "created_at": time.time()
        }
        
        # Ajouter au stockage local
        if thread_id not in messages_storage:
            messages_storage[thread_id] = []
        messages_storage[thread_id].append(message_data)
        
        # Tenter d'envoyer via Azure AI Foundry si disponible
        if AI_FOUNDRY_CONFIG["PROJECT_ENDPOINT"]:
            try:
                project_client = get_ai_project_client()
                with project_client:
                    agents_client = project_client.agents
                    message = agents_client.messages.create(
                        thread_id=thread_id,
                        role=role,
                        content=message_content
                    )
                    message_id = message.id
                    logging.info(f"Message envoyé via Azure AI Foundry: {message_id}")
                    
            except Exception as e:
                logging.warning(f"Échec d'envoi de message via Azure AI Foundry: {e}")
        
        return func.HttpResponse(
            json.dumps({
                "success": True,
                "message_id": message_id,
                "thread_id": thread_id
            }),
            status_code=201,
            mimetype="application/json"
        )
        
    except Exception as e:
        logging.error(f"Erreur lors de l'envoi du message: {e}")
        return func.HttpResponse(
            json.dumps({
                "error": "Erreur lors de l'envoi du message",
                "details": str(e)
            }),
            status_code=500,
            mimetype="application/json"
        )


@app.route(route="run-agent", methods=["POST"])
def run_agent(req: func.HttpRequest) -> func.HttpResponse:
    """Exécuter un agent sur un thread"""
    logging.info("Exécution d'un agent")
    
    try:
        req_body = req.get_json()
        if not req_body:
            return func.HttpResponse(
                json.dumps({"error": "Corps de requête JSON requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        thread_id = req_body.get("thread_id")
        agent_id = req_body.get("agent_id")
        
        if not thread_id or not agent_id:
            return func.HttpResponse(
                json.dumps({"error": "thread_id et agent_id sont requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        # Vérifier que l'agent et le thread existent
        if agent_id not in agents_storage:
            return func.HttpResponse(
                json.dumps({"error": f"Agent {agent_id} non trouvé"}),
                status_code=404,
                mimetype="application/json"
            )
        
        if thread_id not in threads_storage:
            return func.HttpResponse(
                json.dumps({"error": f"Thread {thread_id} non trouvé"}),
                status_code=404,
                mimetype="application/json"
            )
        
        run_id = f"run_{int(time.time())}_{random.randint(1000, 9999)}"
        
        # Simuler l'exécution d'agent
        # En production, utiliser le vrai client Azure AI Foundry
        if AI_FOUNDRY_CONFIG["PROJECT_ENDPOINT"]:
            try:
                project_client = get_ai_project_client()
                with project_client:
                    agents_client = project_client.agents
                    run = agents_client.runs.create_and_process(
                        thread_id=thread_id,
                        agent_id=agent_id
                    )
                    run_id = run.id
                    run_status = run.status
                    logging.info(f"Agent exécuté via Azure AI Foundry: {run_id}, statut: {run_status}")
                    
                    return func.HttpResponse(
                        json.dumps({
                            "success": True,
                            "run_id": run_id,
                            "status": run_status,
                            "thread_id": thread_id,
                            "agent_id": agent_id
                        }),
                        status_code=200,
                        mimetype="application/json"
                    )
                    
            except Exception as e:
                logging.warning(f"Échec d'exécution d'agent via Azure AI Foundry: {e}")
        
        # Mode développement - simulation
        return func.HttpResponse(
            json.dumps({
                "success": True,
                "run_id": run_id,
                "status": "completed",
                "thread_id": thread_id,
                "agent_id": agent_id,
                "message": "Simulation d'exécution d'agent (mode développement)"
            }),
            status_code=200,
            mimetype="application/json"
        )
        
    except Exception as e:
        logging.error(f"Erreur lors de l'exécution de l'agent: {e}")
        return func.HttpResponse(
            json.dumps({
                "error": "Erreur lors de l'exécution de l'agent",
                "details": str(e)
            }),
            status_code=500,
            mimetype="application/json"
        )


@app.route(route="get-messages/{thread_id}", methods=["GET"])
def get_messages(req: func.HttpRequest) -> func.HttpResponse:
    """Récupérer les messages d'un thread"""
    thread_id = req.route_params.get('thread_id')
    logging.info(f"Récupération des messages du thread: {thread_id}")
    
    try:
        if not thread_id:
            return func.HttpResponse(
                json.dumps({"error": "thread_id requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        # Vérifier que le thread existe
        if thread_id not in threads_storage:
            return func.HttpResponse(
                json.dumps({"error": f"Thread {thread_id} non trouvé"}),
                status_code=404,
                mimetype="application/json"
            )
        
        messages = messages_storage.get(thread_id, [])
        
        return func.HttpResponse(
            json.dumps({
                "success": True,
                "thread_id": thread_id,
                "messages": messages,
                "count": len(messages)
            }),
            status_code=200,
            mimetype="application/json"
        )
        
    except Exception as e:
        logging.error(f"Erreur lors de la récupération des messages: {e}")
        return func.HttpResponse(
            json.dumps({
                "error": "Erreur lors de la récupération des messages",
                "details": str(e)
            }),
            status_code=500,
            mimetype="application/json"
        )


@app.route(route="chat", methods=["POST"])
def chat_with_permanent_agent(req: func.HttpRequest) -> func.HttpResponse:
    """API simplifiée pour discuter avec l'agent permanent"""
    logging.info("Chat avec l'agent permanent")
    
    try:
        req_body = req.get_json()
        if not req_body:
            return func.HttpResponse(
                json.dumps({"error": "Corps de requête JSON requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        message = req_body.get("message")
        thread_id = req_body.get("thread_id")  # Optionnel, créé automatiquement si absent
        
        if not message:
            return func.HttpResponse(
                json.dumps({"error": "Le champ 'message' est requis"}),
                status_code=400,
                mimetype="application/json"
            )
        
        # Obtenir l'ID de l'agent permanent
        try:
            agent_id = get_permanent_agent_id()
        except ValueError as e:
            return func.HttpResponse(
                json.dumps({
                    "error": "Agent permanent non configuré",
                    "details": str(e),
                    "setup_required": True
                }),
                status_code=503,
                mimetype="application/json"
            )
        
        # Créer un thread si nécessaire
        if not thread_id:
            # Créer le thread dans Azure AI Foundry d'abord
            if AI_FOUNDRY_CONFIG["PROJECT_ENDPOINT"]:
                try:
                    project_client = get_ai_project_client()
                    with project_client:
                        agents_client = project_client.agents
                        thread = agents_client.threads.create()
                        thread_id = thread.id
                        logging.info(f"Thread créé dans Azure AI Foundry: {thread_id}")
                except Exception as e:
                    logging.warning(f"Échec de création de thread via Azure AI Foundry: {e}")
                    # Fallback vers thread local
                    thread_id = f"thread_{int(time.time())}_{random.randint(1000, 9999)}"
            else:
                thread_id = f"thread_{int(time.time())}_{random.randint(1000, 9999)}"
            
            # Stocker localement aussi
            threads_storage[thread_id] = {
                "id": thread_id,
                "created_at": time.time(),
                "messages": []
            }
            messages_storage[thread_id] = []
            logging.info(f"Thread configuré: {thread_id}")
        
        # Vérifier que le thread existe localement
        elif thread_id not in threads_storage:
            return func.HttpResponse(
                json.dumps({"error": f"Thread {thread_id} non trouvé"}),
                status_code=404,
                mimetype="application/json"
            )
        
        # Ajouter le message utilisateur
        message_id = f"msg_{int(time.time())}_{random.randint(1000, 9999)}"
        message_data = {
            "id": message_id,
            "thread_id": thread_id,
            "role": "user",
            "content": message,
            "created_at": time.time()
        }
        messages_storage[thread_id].append(message_data)
        
        # Exécuter l'agent permanent
        run_id = f"run_{int(time.time())}_{random.randint(1000, 9999)}"
        
        # Simuler l'exécution de l'agent (en mode développement)
        if AI_FOUNDRY_CONFIG["PROJECT_ENDPOINT"]:
            try:
                project_client = get_ai_project_client()
                with project_client:
                    agents_client = project_client.agents
                    
                    # Envoyer le message via Azure AI Foundry
                    agents_client.messages.create(
                        thread_id=thread_id,
                        role="user",
                        content=message
                    )
                    
                    # Exécuter l'agent
                    run = agents_client.runs.create_and_process(
                        thread_id=thread_id,
                        agent_id=agent_id
                    )
                    
                    run_status = run.status
                    logging.info(f"Agent permanent exécuté: {run.id}, statut: {run_status}")
                    
                    return func.HttpResponse(
                        json.dumps({
                            "success": True,
                            "thread_id": thread_id,
                            "message_id": message_id,
                            "run_id": run.id,
                            "status": run_status,
                            "agent_id": agent_id,
                            "agent_name": permanent_agent_config.get("name", "Agent permanent")
                        }),
                        status_code=200,
                        mimetype="application/json"
                    )
                    
            except Exception as e:
                logging.warning(f"Échec d'exécution via Azure AI Foundry: {e}")
        
        # Mode développement - simulation
        return func.HttpResponse(
            json.dumps({
                "success": True,
                "thread_id": thread_id,
                "message_id": message_id,
                "run_id": run_id,
                "status": "completed",
                "agent_id": agent_id,
                "agent_name": permanent_agent_config.get("name", "Agent permanent"),
                "message": "Simulation d'exécution d'agent permanent (mode développement)",
                "simulation_mode": True
            }),
            status_code=200,
            mimetype="application/json"
        )
        
    except Exception as e:
        logging.error(f"Erreur lors du chat avec l'agent permanent: {e}")
        return func.HttpResponse(
            json.dumps({
                "error": "Erreur lors du chat avec l'agent permanent",
                "details": str(e)
            }),
            status_code=500,
            mimetype="application/json"
        )


@app.route(route="agent-info", methods=["GET"])
def get_agent_info(req: func.HttpRequest) -> func.HttpResponse:
    """Obtenir les informations de l'agent permanent configuré"""
    
    try:
        if not permanent_agent_config:
            return func.HttpResponse(
                json.dumps({
                    "configured": False,
                    "message": "Aucun agent permanent configuré",
                    "setup_required": True
                }),
                status_code=200,
                mimetype="application/json"
            )
        
        # Masquer les informations sensibles
        safe_config = {
            "configured": True,
            "agent_id": permanent_agent_config.get("agent_id"),
            "name": permanent_agent_config.get("name"),
            "source": permanent_agent_config.get("source"),
            "allowed_tools": permanent_agent_config.get("allowed_tools", []),
            "mcp_server_url": permanent_agent_config.get("mcp_server_url"),
            "created_at": permanent_agent_config.get("created_at")
        }
        
        return func.HttpResponse(
            json.dumps(safe_config),
            status_code=200,
            mimetype="application/json"
        )
        
    except Exception as e:
        logging.error(f"Erreur lors de la récupération des infos agent: {e}")
        return func.HttpResponse(
            json.dumps({
                "error": "Erreur lors de la récupération des informations",
                "details": str(e)
            }),
            status_code=500,
            mimetype="application/json"
        )
