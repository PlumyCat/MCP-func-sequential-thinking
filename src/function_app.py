import json
import logging
import os
import time
import random
import string
from typing import Dict, List, Any

import azure.functions as func
from openai import AzureOpenAI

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
