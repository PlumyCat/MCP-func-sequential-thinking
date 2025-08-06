# Guide de Création d'Agent Azure AI Foundry

## 🎯 Vue d'ensemble

Ce guide explique comment créer un agent permanent Azure AI Foundry pour utiliser les outils MCP de ce serveur.

## 📋 Prérequis

- Azure AI Foundry Hub et Project déployés
- Compte Azure avec permissions sur le projet
- Serveur MCP déployé et accessible

## 🚀 Création de l'agent via le portail

### 1. Accéder à Azure AI Foundry

1. Aller sur [ai.azure.com](https://ai.azure.com)
2. Se connecter avec votre compte Azure
3. Sélectionner votre projet

### 2. Créer l'agent

1. **Navigation :** Cliquer sur "Agents" dans le menu de gauche
2. **Création :** Cliquer sur "Create agent"
3. **Configuration :**
   ```
   Name: mcp-production-agent
   Model: gpt-4o (ou votre modèle déployé)
   Instructions: Voir ci-dessous
   ```

### 3. Instructions pour l'agent

```text
Tu es un assistant intelligent de production qui utilise les outils MCP pour aider les utilisateurs.

Tu as accès à ces outils MCP :
- build_prompt : Pour construire des prompts structurés d'analyse séquentielle
- sequential_thinking : Pour faire de l'analyse étape par étape avec Azure OpenAI

Utilise ces outils de manière intelligente pour fournir les meilleures réponses possibles. 
Sois professionnel, précis et utile dans tes réponses.
```

### 4. Configuration des outils MCP (optionnel)

Si l'interface le permet, ajouter la connexion MCP :
```
Type: MCP
Server URL: https://votre-function-app.azurewebsites.net/runtime/webhooks/mcp/sse
Allowed Tools: build_prompt, sequential_thinking
```

### 5. Récupérer l'Agent ID

Une fois créé, noter l'Agent ID qui commence par `asst_` (exemple : `asst_R1vd51ZKX2orCrunoKmdMKjq`)

## ⚙️ Configuration de l'application

### Variables d'environnement

Ajouter dans `local.settings.json` ou variables d'environnement Azure :

```json
{
  "Values": {
    "PROJECT_ENDPOINT": "https://votre-projet.eastus.inference.ml.azure.com",
    "MODEL_DEPLOYMENT_NAME": "gpt-4o",
    "PERMANENT_AGENT_ID": "asst_votre_agent_id_ici"
  }
}
```

### Configuration Azure Functions

Pour le déploiement en production :

```bash
# Configurer les variables d'environnement
az functionapp config appsettings set \
  --name "votre-function-app" \
  --resource-group "votre-resource-group" \
  --settings \
    "PROJECT_ENDPOINT=https://votre-projet.eastus.inference.ml.azure.com" \
    "MODEL_DEPLOYMENT_NAME=gpt-4o" \
    "PERMANENT_AGENT_ID=asst_votre_agent_id_ici"
```

## 🧪 Test de l'agent

### Test local

```bash
# Démarrer le serveur
cd src && func start

# Tester l'agent
python test_permanent_agent.py
```

### Test de l'API

```bash
curl -X POST http://localhost:7071/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Bonjour ! Peux-tu utiliser sequential_thinking pour analyser cette question ?"}'
```

## 🔧 Dépannage

### Agent non trouvé
- Vérifier que l'Agent ID est correct dans la configuration
- S'assurer que l'agent existe dans Azure AI Foundry

### Erreurs de permissions
- Vérifier les rôles RBAC sur le projet Azure AI Foundry
- S'assurer d'avoir le rôle "Azure AI Developer"

### Erreurs de connexion MCP
- Vérifier que le serveur MCP est accessible
- Tester l'endpoint MCP avec MCP Inspector

## 📚 Ressources

- [Documentation Azure AI Foundry](https://docs.microsoft.com/azure/ai-foundry/)
- [Model Context Protocol](https://modelcontextprotocol.io/)
- [Guide Entra ID](guide_entra_id_setup.md)