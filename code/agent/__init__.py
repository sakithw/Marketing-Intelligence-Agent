"""Evidence-grounded campaign intelligence."""
from .model_client import ModelClient,ModelConfig,MockModelClient,ModelAPIError
from .orchestrator import enrich_plan,set_allocation_validator
from .backend_adapter import BackendServices,adapt_backend_bundle,validate_complete_plan
