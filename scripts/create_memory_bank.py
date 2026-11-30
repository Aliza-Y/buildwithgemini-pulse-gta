import vertexai

PROJECT_ID = "project-869223d4-d271-4096-be9"
LOCATION = "us-central1"

print(f"Connecting to Vertex AI in {PROJECT_ID} ({LOCATION})...")
client = vertexai.Client(project=PROJECT_ID, location=LOCATION)

try:
    print("Listing existing reasoning engines...")
    engines = list(client.agent_engines.list())
    print(f"Found {len(engines)} existing agent engines:")
    for eng in engines:
        print(f" - {eng.api_resource.name}")
except Exception as e:
    print(f"List failed or not supported: {e}")

try:
    print("\nCreating Memory Bank instance (Agent Engine)...")
    memory_bank = client.agent_engines.create()
    resource_name = memory_bank.api_resource.name
    memory_bank_id = resource_name.split("/")[-1]
    print(f"SUCCESS! MEMORY_BANK_ID: {memory_bank_id}")
    print(f"Resource name: {resource_name}")
except Exception as e:
    print(f"Creation failed: {e}")
