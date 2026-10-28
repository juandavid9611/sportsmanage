# api (jmanage-api)
Management Tool

Steps to deploy:
1. Perform needed changes
2. pip freeze > requirements.txt (if changes on pip dependencies)
3. ./package_for_lambda.sh
4. Run cdk deploy on the infra project (`../infra`). The infra stack reads `api/lambda_function.zip` (path `../api/lambda_function.zip` relative to `infra/`).