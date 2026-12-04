"""The HR module: the HRMS domain as a Django app inside the company's own database.

docs/integration/INTEGRATION_PLAN.md and CONTRACTS.md. Sub-packages are modules with exclusive ownership during the
parallel build; `models.py` gathers every module's models for Django; `api.py` mounts every module's urls under /api/hr/.
"""
