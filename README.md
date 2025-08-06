<!--
---
name: Remote MCP with Azure Functions (Python)
description: Run a remote MCP server on Azure functions.  
page_type: sample
languages:
- python
- bicep
- azdeveloper
products:
- azure-functions
- azure
urlFragment: remote-mcp-functions-python
---
-->

# Getting Started with Remote MCP Servers using Azure Functions (Python)

This is a quickstart template to easily build and deploy a custom remote MCP server to the cloud using Azure Functions with Python. You can clone/restore/run on your local machine with debugging, and `azd up` to have it in the cloud in a couple minutes. The MCP server is secured by design using keys and HTTPS, and allows more options for OAuth using built-in auth and/or [API Management](https://aka.ms/mcp-remote-apim-auth) as well as network isolation using VNET.

If you're looking for this sample in more languages check out the [.NET/C#](https://github.com/Azure-Samples/remote-mcp-functions-dotnet) and [Node.js/TypeScript](https://github.com/Azure-Samples/remote-mcp-functions-typescript) versions.

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/Azure-Samples/remote-mcp-functions-python)

Below is the architecture diagram for the Remote MCP Server using Azure Functions:

![Architecture Diagram](architecture-diagram.png)

## Prerequisites

+ [Python](https://www.python.org/downloads/) version 3.11 or higher
+ [Azure Functions Core Tools](https://learn.microsoft.com/azure/azure-functions/functions-run-local?pivots=programming-language-python#install-the-azure-functions-core-tools) >= `4.0.7030`
+ [Azure Developer CLI](https://aka.ms/azd)
+ To use Visual Studio Code to run and debug locally:
  + [Visual Studio Code](https://code.visualstudio.com/)
  + [Azure Functions extension](https://marketplace.visualstudio.com/items?itemName=ms-azuretools.vscode-azurefunctions)

## Prepare your local environment



## Run your MCP Server locally from the terminal

1. Change to the src folder in a new terminal window:

   ```shell
   cd src
   ```

1. Install Python dependencies:

   ```shell
   pip install -r requirements.txt
   ```

>**Note** it is a best practice to create a Virtual Environment before doing the `pip install` to avoid dependency issues/collisions, or if you are running in CodeSpaces.  See [Python Environments in VS Code](https://code.visualstudio.com/docs/python/environments#_creating-environments) for more information.

1. Start the Functions host locally:

   ```shell
   func start
   ```

> **Note** by default this will use the webhooks route: `/runtime/webhooks/mcp/sse`.  Later we will use this in Azure to set the key on client/host calls: `/runtime/webhooks/mcp/sse?code=<system_key>`

## Connect to the *local* MCP server from a client/host

### VS Code - Copilot agent mode

1. **Add MCP Server** from command palette and add URL to your running Function app's SSE endpoint:

    ```shell
    http://0.0.0.0:7071/runtime/webhooks/mcp/sse
    ```

1. **List MCP Servers** from command palette and start the server
1. In Copilot chat agent mode enter a prompt to trigger the tool, e.g., select some code and enter this prompt

    ```plaintext
    Say Hello
    ```

    ```plaintext
    Save this snippet as snippet1 
    ```

    ```plaintext
    Retrieve snippet1 and apply to newFile.py
    ```

1. When prompted to run the tool, consent by clicking **Continue**

1. When you're done, press Ctrl+C in the terminal window to stop the Functions host process.


## MCP Tools Available

This MCP server provides two tools for sequential thinking and prompt engineering:

### Sequential Thinking Tools

1. **`build_prompt`** - Build prompts for sequential thinking analysis
   - Parameters:
     - `stage` (string): "initial", "intermediate", or "final"
     - `question` (string): The question to analyze  
     - `thoughts` (string): JSON string of previous thoughts (use a JSON array as string)
     - `step` (number): Current step number
     - `totalThoughts` (number): Total number of steps
   - Returns a structured prompt for the given analysis stage

2. **`sequential_thinking`** - AI-powered sequential analysis with Azure OpenAI
   - Parameters:
     - `question` (string): Question to analyze step by step
     - `estimatedThoughts` (number): Number of thinking steps (default: 5, max: 20)
   - Returns complete sequential analysis with AI-generated thoughts and final answer
   - **Requires Azure OpenAI configuration (see Environment Variables section)**


### Usage Examples


**Sequential thinking analysis:**
```plaintext
Analyze step by step: "How can I optimize database performance?"
```

**Prompt building:**
```plaintext
Build an initial prompt for analyzing: "What are the benefits of microservices?"
```

## Azure AI Foundry Agent Management

This MCP server now includes Azure AI Foundry integration, allowing you to create and manage AI agents that can use MCP tools. The agents can access all the MCP tools available in this server.

### Available Agent API Endpoints

#### 1. Create Agent
**POST** `/api/create-agent`

Create a new Azure AI Foundry agent with MCP tool access.

```json
{
  "name": "my-agent",
  "instructions": "You are a helpful assistant that can use MCP tools.",
  "allowed_tools": ["build_prompt", "sequential_thinking"]
}
```

**Response:**
```json
{
  "success": true,
  "agent_id": "agent_1234567890_5678",
  "name": "my-agent",
  "mcp_server_url": "http://localhost:7071/runtime/webhooks/mcp/sse",
  "allowed_tools": ["build_prompt", "sequential_thinking"]
}
```

#### 2. Create Thread
**POST** `/api/create-thread`

Create a new conversation thread.

**Response:**
```json
{
  "success": true,
  "thread_id": "thread_1234567890_5678"
}
```

#### 3. Send Message
**POST** `/api/send-message`

Send a message to a thread.

```json
{
  "thread_id": "thread_1234567890_5678",
  "message": "Can you help me analyze this question using sequential thinking?",
  "role": "user"
}
```

#### 4. Run Agent
**POST** `/api/run-agent`

Execute an agent on a thread to process messages and potentially use MCP tools.

```json
{
  "thread_id": "thread_1234567890_5678",
  "agent_id": "agent_1234567890_5678"
}
```

#### 5. Get Messages
**GET** `/api/get-messages/{thread_id}`

Retrieve all messages from a thread.

### Usage Example

You can test the Azure AI Foundry integration using the provided test script:

```bash
# Make sure the function app is running
cd src
func start

# In another terminal, run the test script
python test_azure_ai_foundry.py
```

The test script demonstrates:
1. Creating an agent with MCP tools
2. Creating a conversation thread
3. Sending messages
4. Running the agent to process messages
5. Retrieving conversation history

### Production-Ready Permanent Agent

This system supports **permanent Azure AI Foundry agents** that are created once and reused for all conversations, providing enterprise-grade AI capabilities with MCP tool integration.

#### Setup Permanent Agent

1. **Create agent via Azure AI Foundry Studio** (recommended):
   - Go to [ai.azure.com](https://ai.azure.com)
   - Navigate to your project → Agents → Create agent
   - Configure with MCP tools (see [Agent Setup Guide](agent_setup_guide.md))
   - Copy the agent ID (starts with `asst_`)

2. **Configure the agent ID**:
   ```bash
   # In local.settings.json
   "PERMANENT_AGENT_ID": "asst_your_agent_id_here"
   
   # Or as environment variable for production
   export PERMANENT_AGENT_ID="asst_your_agent_id_here"
   ```

#### Simplified Chat API

Once the permanent agent is configured, use the simplified chat API:

**POST** `/api/chat`
```json
{
  "message": "Can you use sequential_thinking to analyze this question?",
  "thread_id": "optional-existing-thread-id"
}
```

**Response:**
```json
{
  "success": true,
  "thread_id": "thread_7URyTeY4iDwELbYkLN2kuPAS",
  "message_id": "msg_1754474605_9422",
  "run_id": "run_1754474605_1234",
  "status": "completed",
  "agent_id": "asst_R1vd51ZKX2orCrunoKmdMKjq",
  "agent_name": "mcp-production-agent"
}
```

#### Additional API Endpoints

- **GET** `/api/agent-info` - Get permanent agent information
- **GET** `/api/get-messages/{thread_id}` - Retrieve thread messages
- **POST** `/api/create-agent` - Create additional agents (development)
- **POST** `/api/create-thread` - Create conversation threads
- **POST** `/api/send-message` - Send messages to threads
- **POST** `/api/run-agent` - Execute agents on threads

### Development vs Production Mode

- **Development Mode**: When `PROJECT_ENDPOINT` is not configured, the system works in simulation mode using local storage
- **Production Mode**: When properly configured with Azure AI Foundry credentials, the system uses the real Azure AI Foundry APIs
- **Permanent Agent Mode**: Uses a pre-configured agent for all interactions, eliminating the need to create agents dynamically

## Environment Variables

### Azure OpenAI Configuration

To use the sequential thinking tools, you need to configure Azure OpenAI credentials:

**Required Azure OpenAI variables:**
- `AZURE_OPENAI_API_KEY`: Your Azure OpenAI resource API key
- `AZURE_OPENAI_ENDPOINT`: Your Azure OpenAI resource endpoint URL
- `AZURE_OPENAI_DEPLOYMENT_NAME`: The name of your GPT model deployment
- `AZURE_OPENAI_API_VERSION`: API version (default: "2025-01-01-preview")

### Azure AI Foundry Configuration

To use the Azure AI Foundry agent features, configure these additional variables:

**Required Azure AI Foundry variables:**
- `PROJECT_ENDPOINT`: Your Azure AI Foundry project endpoint URL
- `MODEL_DEPLOYMENT_NAME`: The name of your model deployment (default: "gpt-4o")
- `PERMANENT_AGENT_ID`: Your permanent agent ID (starts with "asst_")
- `AZURE_CLIENT_ID`: Azure client ID (optional, for service principal authentication)
- `AZURE_TENANT_ID`: Azure tenant ID (optional, for service principal authentication)
- `AZURE_CLIENT_SECRET`: Azure client secret (optional, for service principal authentication)

### Complete Configuration Example

Add these to your `src/local.settings.json` for local development:

```json
{
  "IsEncrypted": false,
  "Values": {
    "AzureWebJobsStorage": "DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1;",
    "FUNCTIONS_WORKER_RUNTIME": "python",
    "AZURE_OPENAI_API_KEY": "your-azure-openai-api-key",
    "AZURE_OPENAI_ENDPOINT": "https://your-resource.openai.azure.com/",
    "AZURE_OPENAI_API_VERSION": "2025-01-01-preview",
    "AZURE_OPENAI_DEPLOYMENT_NAME": "your-gpt-model-deployment-name",
    "PROJECT_ENDPOINT": "https://your-project.eastus.inference.ml.azure.com",
    "MODEL_DEPLOYMENT_NAME": "gpt-4o",
    "PERMANENT_AGENT_ID": "asst_your_agent_id_here",
    "AZURE_CLIENT_ID": "",
    "AZURE_TENANT_ID": "",
    "AZURE_CLIENT_SECRET": ""
  }
}
```

> **Note:** Without the Azure OpenAI credentials configured, the sequential thinking tools will return an error message. Without the Azure AI Foundry credentials, the agent management features will work in local simulation mode only.

### MCP Inspector

1. In a **new terminal window**, install and run MCP Inspector

    ```shell
    npx @modelcontextprotocol/inspector
    ```

2. CTRL click to load the MCP Inspector web app from the URL displayed by the app (e.g. http://0.0.0.0:5173/#resources)
3. Set the transport type to `SSE`
4. Set the URL to your running Function app's SSE endpoint and **Connect**:

    ```shell
    http://0.0.0.0:7071/runtime/webhooks/mcp/sse
    ```

>**Note** this step will not work in CodeSpaces.  Please move on to Deploy to Remote MCP.  

5. **List Tools**.  Click on a tool and **Run Tool**.

**Alternative:** You can also launch MCP Inspector directly with the URL:

```shell
npx @modelcontextprotocol/inspector http://0.0.0.0:7071/runtime/webhooks/mcp/sse
```



## Deploy to Azure for Remote MCP

Run this [azd](https://aka.ms/azd) command to provision the function app, with any required Azure resources, and deploy your code:

```shell
azd up
```

You can opt-in to a VNet being used in the sample. To do so, do this before `azd up`

```bash
azd env set VNET_ENABLED true
```

Additionally, [API Management]() can be used for improved security and policies over your MCP Server, and [App Service built-in authentication](https://learn.microsoft.com/azure/app-service/overview-authentication-authorization) can be used to set up your favorite OAuth provider including Entra.  

## Connect to your *remote* MCP server function app from a client

Your client will need a key in order to invoke the new hosted SSE endpoint, which will be of the form `https://<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse`. The hosted function requires a system key by default which can be obtained from the [portal](https://learn.microsoft.com/azure/azure-functions/function-keys-how-to?tabs=azure-portal) or the CLI (`az functionapp keys list --resource-group <resource_group> --name <function_app_name>`). Obtain the system key named `mcp_extension`.

### Connect to remote MCP server in MCP Inspector

For MCP Inspector, you can include the key in the URL:

```plaintext
https://<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse?code=<your-mcp-extension-system-key>
```

**Launch MCP Inspector directly with the remote URL:**

```shell
npx @modelcontextprotocol/inspector https://<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse?code=<your-mcp-extension-system-key>
```

### Connect to remote MCP server in VS Code - GitHub Copilot
For GitHub Copilot within VS Code, you should instead set the key as the `x-functions-key` header in `mcp.json`, and you would just use `https://<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse` for the URL. The following example uses an input and will prompt you to provide the key when you start the server from VS Code.  Note [mcp.json](.vscode/mcp.json) has already been included in this repo and will be picked up by VS Code.  Click Start on the server to be prompted for values including `functionapp-name` (in your /.azure/*/.env file) and `functions-mcp-extension-system-key` which can be obtained from CLI command above or API Keys in the portal for the Function App.  

```json
{
    "inputs": [
        {
            "type": "promptString",
            "id": "functions-mcp-extension-system-key",
            "description": "Azure Functions MCP Extension System Key",
            "password": true
        },
        {
            "type": "promptString",
            "id": "functionapp-name",
            "description": "Azure Functions App Name"
        }
    ],
    "servers": {
        "remote-mcp-function": {
            "type": "sse",
            "url": "https://${input:functionapp-name}.azurewebsites.net/runtime/webhooks/mcp/sse",
            "headers": {
                "x-functions-key": "${input:functions-mcp-extension-system-key}"
            }
        },
        "local-mcp-function": {
            "type": "sse",
            "url": "http://0.0.0.0:7071/runtime/webhooks/mcp/sse"
        }
    }
}
```

For MCP Inspector, you can include the key in the URL: `https://<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse?code=<your-mcp-extension-system-key>`.

For GitHub Copilot within VS Code, you should instead set the key as the `x-functions-key` header in `mcp.json`, and you would just use `https://<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse` for the URL. The following example uses an input and will prompt you to provide the key when you start the server from VS Code:

```json
{
    "inputs": [
        {
            "type": "promptString",
            "id": "functions-mcp-extension-system-key",
            "description": "Azure Functions MCP Extension System Key",
            "password": true
        }
    ],
    "servers": {
        "my-mcp-server": {
            "type": "sse",
            "url": "<funcappname>.azurewebsites.net/runtime/webhooks/mcp/sse",
            "headers": {
                "x-functions-key": "${input:functions-mcp-extension-system-key}"
            }
        }
    }
}
```

## Redeploy your code

You can run the `azd up` command as many times as you need to both provision your Azure resources and deploy code updates to your function app.

>[!NOTE]
>Deployed code files are always overwritten by the latest deployment package.

## Clean up resources

When you're done working with your function app and related resources, you can use this command to delete the function app and its related resources from Azure and avoid incurring any further costs:

```shell
azd down
```

## Helpful Azure Commands

Once your application is deployed, you can use these commands to manage and monitor your application:

```bash
# Get your function app name from the environment file
FUNCTION_APP_NAME=$(cat .azure/$(cat .azure/config.json | jq -r '.defaultEnvironment')/env.json | jq -r '.FUNCTION_APP_NAME')
echo $FUNCTION_APP_NAME

# Get resource group 
RESOURCE_GROUP=$(cat .azure/$(cat .azure/config.json | jq -r '.defaultEnvironment')/env.json | jq -r '.AZURE_RESOURCE_GROUP')
echo $RESOURCE_GROUP

# View function app logs
az webapp log tail --name $FUNCTION_APP_NAME --resource-group $RESOURCE_GROUP

# Redeploy the application without provisioning new resources
azd deploy
```


## Source Code

The function code for the `build_prompt` and `sequential_thinking` endpoints are defined in the Python files in the `src` directory. The MCP function annotations expose these functions as MCP Server tools.

See `src/function_app.py` for the implementation of these tools.


Note that the `host.json` file also includes a reference to the experimental bundle, which is required for apps using this feature:

```json
"extensionBundle": {
  "id": "Microsoft.Azure.Functions.ExtensionBundle.Experimental",
  "version": "[4.*, 5.0.0)"
}
```

## Next Steps

- Add [API Management](https://aka.ms/mcp-remote-apim-auth) to your MCP server (auth, gateway, policies, more!)
- Add [built-in auth](https://learn.microsoft.com/en-us/azure/app-service/overview-authentication-authorization) to your MCP server
- Enable VNET using VNET_ENABLED=true flag
- Learn more about [related MCP efforts from Microsoft](https://github.com/microsoft/mcp/tree/main/Resources)
