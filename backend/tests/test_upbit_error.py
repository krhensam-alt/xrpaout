import unittest
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from unittest.mock import MagicMock


class TestUpbitErrorHandling(unittest.TestCase):
    def setUp(self):
        self.original_pyupbit = sys.modules.get('pyupbit', None)
        mock_pyupbit = MagicMock()
        sys.modules['pyupbit'] = mock_pyupbit

        from config import config
        config.MOCK_MODE = False
        config.UPBIT_ACCESS_KEY = "test_access"
        config.UPBIT_SECRET_KEY = "test_secret"

        from backend.upbit_client import UpbitClient
        self.client = UpbitClient()

    def tearDown(self):
        if self.original_pyupbit:
            sys.modules['pyupbit'] = self.original_pyupbit
        else:
            del sys.modules['pyupbit']

    def test_error_dict_raises_runtime_error_with_no_authorization_ip(self):
        """(a) 오류 dict 를 받으면 예외 메시지에 "no_authorization_ip"가 들어간다."""
        self.client.upbit.get_balances.return_value = {
            "error": {
                "name": "no_authorization_ip",
                "message": "IP 주소가 등록되지 않았습니다."
            }
        }

        with self.assertRaises(RuntimeError) as ctx:
            self.client.get_balances()

        self.assertIn("no_authorization_ip", str(ctx.exception))

    def test_valid_list_returns_balances(self):
        """(b) 정상 리스트를 받으면 기존과 같은 잔고를 계산한다."""
        self.client.upbit.get_balances.return_value = [
            {
                "currency": "KRW",
                "balance": 50000.0,
                "locked": 0.0
            },
            {
                "currency": "XRP",
                "balance": 100.0,
                "locked": 0.0,
                "avg_buy_price": 750.0
            }
        ]
        self.client.upbit.get_order = MagicMock(return_value=[])

        result = self.client.get_balances()

        self.assertEqual(result["krw"], 50000.0)
        self.assertEqual(result["xrp"], 100.0)
        self.assertEqual(result["avg_buy_price"], 750.0)
        self.assertFalse(result["is_mock"])

    def test_invalid_type_raises_runtime_error(self):
        """형식이 리스트도 dict 도 아니면 RuntimeError 를 던진다."""
        self.client.upbit.get_balances.return_value = "invalid_response"

        with self.assertRaises(RuntimeError) as ctx:
            self.client.get_balances()

        self.assertIn("업비트 잔고 응답 형식 이상", str(ctx.exception))


if __name__ == '__main__':
    unittest.main()
