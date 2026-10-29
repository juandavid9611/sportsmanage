#!/usr/bin/env python3
import os

from dotenv import load_dotenv
load_dotenv()

import aws_cdk as cdk

from sportsmanage_infra.sportsmanage_infra_stack import SportsManageInfraStack


app = cdk.App()
env_name = os.environ.get("CDK_ENV", "dev")

# The stack ids below are the deployed CloudFormation stack names and they prefix every table name:
# do NOT rename them (that would replace the stack and its data). Only the Python names are SportsManage.
if env_name == "prod":
    SportsManageInfraStack(app, "JmanageInfraStack", "prod")
else:
    SportsManageInfraStack(app, "JmanageInfraStack-dev", "dev")

app.synth()
