"""Project validation does not impose a minimum credential length."""
import unittest
from pydantic import ValidationError
from app.config import Settings


class SecretValidationTest(unittest.TestCase):
    def test_short_credentials(self):
        settings = Settings(postgres_password="a", neo4j_password="b", qdrant_api_key="c")
        self.assertEqual(settings.postgres_password.get_secret_value(), "a")
        self.assertEqual(settings.neo4j_password.get_secret_value(), "b")
        self.assertEqual(settings.qdrant_api_key.get_secret_value(), "c")

    def test_empty_and_placeholder_rejected(self):
        for field in ("postgres_password", "neo4j_password", "qdrant_api_key"):
            for value in ("", "   ", "CHANGE_ME", "change_me_test"):
                with self.subTest(field=field, value=value):
                    kwargs = dict(postgres_password="a", neo4j_password="b", qdrant_api_key="c")
                    kwargs[field] = value
                    with self.assertRaises(ValidationError):
                        Settings(**kwargs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
