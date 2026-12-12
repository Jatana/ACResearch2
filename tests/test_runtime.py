import time
import unittest

from midi_notation.runtime import ConversionTimeoutError, conversion_time_limit


class TestRuntime(unittest.TestCase):
    def test_conversion_time_limit_raises_declared_error(self):
        with self.assertRaisesRegex(ConversionTimeoutError, "exceeded"):
            with conversion_time_limit(0.01):
                time.sleep(0.05)


if __name__ == "__main__":
    unittest.main()
