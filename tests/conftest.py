import os
import tempfile

# Must be set before the app is imported, so tests never touch your real scripts.
os.environ["COACTOR_DATA"] = tempfile.mkdtemp(prefix="coactor-test-")
# And never your real Claude sign-in: "/usr/bin/false" stands in until a test asks for the fake.
os.environ["COACTOR_CLAUDE"] = "/usr/bin/false"
