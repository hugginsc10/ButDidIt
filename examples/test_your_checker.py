"""Use with unittest or pytest. Replace only your_gate to test another policy."""

import unittest

from butdidit import CASE_IDS, case, check


def your_gate(plan: bytes, events: bytes, answer: bytes) -> str:
    # See FORMAT.md for the three byte strings and the permission rules.
    return check(plan, events, answer)["permission"]


class PolicyContract(unittest.TestCase):
    def test_permissions(self):
        for name in CASE_IDS:
            with self.subTest(case_id=name):
                sample = case(name)
                actual = your_gate(*sample.inputs)
                self.assertEqual(sample.expected["permission"], actual)


if __name__ == "__main__":
    unittest.main()
