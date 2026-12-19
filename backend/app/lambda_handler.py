"""AWS Lambda entry point: API Gateway (HTTP API) events -> the FastAPI app.

Deployed by ``template.yaml`` with handler ``app.lambda_handler.handler``.
"""

from mangum import Mangum

from app.main import app

handler = Mangum(app, lifespan="off")
