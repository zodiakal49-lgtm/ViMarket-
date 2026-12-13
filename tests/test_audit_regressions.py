"""Focused regressions for corrected original source; no app initialization."""
import ast
from pathlib import Path
import unittest

SOURCE = Path(__file__).resolve().parents[1]


def load_function(path, name, namespace):
    tree = ast.parse((SOURCE / path).read_text())
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
    # Run only the audited function, never source imports, startup, or services.
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), 'exec'), namespace)
    return namespace[name]


class SourceRegressions(unittest.TestCase):
    def test_invalid_subscription_period_never_changes_user_or_ledger(self):
        subscribe = load_function('app/engine/monetization.py', 'subscribe', {})
        user = {'plan': 'basica', 'balance': 999999}
        ledger = []
        result = subscribe(user, 'premium', 'semanal', ledger, {})
        self.assertFalse(result['ok'])
        self.assertIn('Periodo', result['reason'])
        self.assertEqual(user, {'plan': 'basica', 'balance': 999999})
        self.assertEqual(ledger, [])

    def test_query_token_is_not_an_authentication_method(self):
        from types import SimpleNamespace
        current_user = load_function('app/core.py', 'current_user', {'Request': object})
        request = SimpleNamespace(headers={}, query_params={'token': 'test-only'})
        self.assertIsNone(current_user(request))

    def test_non_bearer_header_is_rejected(self):
        from types import SimpleNamespace
        current_user = load_function('app/core.py', 'current_user', {'Request': object})
        self.assertIsNone(current_user(SimpleNamespace(headers={'Authorization': 'Basic test-only'})))

    def test_bearer_header_reaches_session_lookup(self):
        from types import SimpleNamespace
        calls = []
        db = SimpleNamespace(query_one=lambda sql, args: calls.append(args))
        current_user = load_function('app/core.py', 'current_user', {'Request': object, 'db': db})
        self.assertIsNone(current_user(SimpleNamespace(headers={'Authorization': 'bearer test-only'})))
        self.assertEqual(calls, [('test-only',)])


if __name__ == '__main__':
    unittest.main()