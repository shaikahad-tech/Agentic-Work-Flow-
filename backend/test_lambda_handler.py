import base64
import json
import unittest

from lambda_handler import handler


class LambdaHandlerTests(unittest.TestCase):
    def test_function_url_dispatches_a_json_request(self):
        domain = "example.lambda-url.ap-south-1.on.aws"
        path = "/pipelines/parse"
        event = {
            "version": "2.0",
            "rawPath": path,
            "rawQueryString": "",
            "headers": {"content-type": "application/json", "host": domain},
            "requestContext": {
                "domainName": domain,
                "http": {"method": "POST", "path": path, "sourceIp": "192.0.2.1"},
            },
            "body": base64.b64encode(b'{"nodes":[{"id":"input"}],"edges":[]}').decode(),
            "isBase64Encoded": True,
        }

        response = handler(event, None)

        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(response["headers"]["content-type"], "application/json")
        self.assertEqual(json.loads(response["body"]), {"num_nodes": 1, "num_edges": 0, "is_dag": True})
