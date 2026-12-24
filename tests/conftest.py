"""Las pruebas nunca tocan los datos reales de Mr. C: todo va a una carpeta temporal."""
import os
import tempfile

os.environ["NEO_DATA"] = tempfile.mkdtemp(prefix="neo_tests_")
os.environ.pop("GROQ_API_KEY", None)
