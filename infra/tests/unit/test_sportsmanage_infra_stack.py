import aws_cdk as core
import aws_cdk.assertions as assertions

from sportsmanage_infra.sportsmanage_infra_stack import SportsManageInfraStack

# example tests. To run these tests, uncomment this file along with the example
# resource in sportsmanage_infra/sportsmanage_infra_stack.py
def test_sqs_queue_created():
    app = core.App()
    stack = SportsManageInfraStack(app, "sportsmanage-infra")
    template = assertions.Template.from_stack(stack)

#     template.has_resource_properties("AWS::SQS::Queue", {
#         "VisibilityTimeout": 300
#     })
