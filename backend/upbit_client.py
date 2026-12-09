import pyupbit
import pandas as pd
import numpy as np
import datetime
from config import config

class UpbitClient:
    def __init__(self):
        self.is_mock = config.MOCK_MODE
        self.access = config.UPBIT_ACCESS_KEY
        self.secret = config.UPBIT_SECRET_KEY
        
        if not self.is_mock and self.access and self.secret:
            try:
                self.upbit = pyupbit.Upbit(self.access, self.secret)
                # API 키 유효성 테스트 호출
                self.upbit.get_balances()
            except Exception as e:
                # 실거래 설정인데 조용히 Mock으로 바뀌면 가짜 잔고로 운영되므로 기동을 중단함
                raise RuntimeError(f"업비트 API 인증 실패 (MOCK_MODE=False): {e}")
        elif not self.is_mock:
            raise RuntimeError("MOCK_MODE=False 이지만 UPBIT_ACCESS_KEY/UPBIT_SECRET_KEY가 비어 있습니다.")
            
        # 가상 잔고 상태 (Mock 모드용)
        self.mock_krw = 100000.0
        self.mock_xrp = 150.0
        self.mock_avg_buy_price = 730.0
        self.last_price = 730.0

    def _validate_balances_response(self, resp):
        """업비트 get_balances() 응답을 검증하고 오류 시 RuntimeError 를 던진다."""
        if isinstance(resp, dict):
            if "error" in resp:
                err = resp["error"]
                name = err.get("name", "unknown") if isinstance(err, dict) else str(err)
                message = err.get("message", "no message") if isinstance(err, dict) else str(err)
                raise RuntimeError(f"업비트 API 오류 {name}: {message}")
        if not isinstance(resp, list):
            raise RuntimeError(f"업비트 잔고 응답 형식 이상: {type(resp)}")
        return resp

    def get_ohlcv(self, interval=None, count=100) -> pd.DataFrame:
        """캔들 데이터 조회 (마지막 행은 진행 중인 봉)"""
        interval = interval or config.STRATEGY_INTERVAL
        try:
            df = pyupbit.get_ohlcv("KRW-XRP", interval=interval, count=count)
            if df is not None and not df.empty:
                self.last_price = float(df['close'].iloc[-1])
                return df
        except Exception as e:
            print(f"퍼블릭 캔들 조회 실패: {e}")

        # 실거래 모드에서는 가상 데이터로 매매하지 않도록 None 반환
        if not self.is_mock:
            return None

        # 퍼블릭 API 호출도 실패할 경우 완벽 동작을 위한 가상 캔들 데이터 생성
        now = datetime.datetime.now()
        dates = [now - datetime.timedelta(minutes=config.TRADING_INTERVAL_MINUTES * i) for i in range(count - 1, -1, -1)]
        base_price = self.last_price
        closes = []
        np.random.seed() # 랜덤 시드 리셋
        for _ in range(count):
            change = base_price * np.random.uniform(-0.015, 0.015)
            base_price += change
            closes.append(base_price)
            
        df = pd.DataFrame({
            'open': [c * 0.999 for c in closes],
            'high': [c * 1.008 for c in closes],
            'low': [c * 0.992 for c in closes],
            'close': closes,
            'volume': np.random.uniform(20000, 1000000, size=count)
        }, index=dates)
        self.last_price = float(closes[-1])
        return df

    def get_current_price(self) -> float:
        try:
            price = pyupbit.get_current_price("KRW-XRP")
            if price:
                self.last_price = float(price)
                return self.last_price
        except Exception as e:
            if not self.is_mock:
                raise RuntimeError(f"업비트 현재가 조회 실패: {e}")
        if not self.is_mock:
            raise RuntimeError("업비트 현재가 조회 실패: 빈 응답")
        self.last_price += self.last_price * np.random.uniform(-0.002, 0.002)
        return self.last_price

    def get_orderbook_imbalance(self) -> dict:
        """호가창 매수/매도 잔량 불균형(고래 매수세) 분석"""
        if self.is_mock:
            return {"bid_ask_ratio": 1.0, "strong_buy_wall": False, "strong_sell_wall": False}
        
        try:
            ob = pyupbit.get_orderbook("KRW-XRP")
            if not ob:
                return {"bid_ask_ratio": 1.0, "strong_buy_wall": False, "strong_sell_wall": False}
                
            if isinstance(ob, list):
                ob = ob[0]
                
            total_ask = float(ob.get("total_ask_size", 0))
            total_bid = float(ob.get("total_bid_size", 0))
            
            if total_ask == 0:
                ratio = 1.0
            else:
                ratio = total_bid / total_ask
                
            return {
                "bid_ask_ratio": round(ratio, 2),
                "strong_buy_wall": ratio > 1.5,
                "strong_sell_wall": ratio < 0.6,
            }
        except Exception as e:
            print(f"호가창 조회 실패: {e}")
            return {"bid_ask_ratio": 1.0, "strong_buy_wall": False, "strong_sell_wall": False}

    def get_balances(self) -> dict:
        """계좌 잔고 및 매수 평단가, 거시 지표 조회"""
        current_price = self.get_current_price()
        btc_price = 0.0
        try:
            bp = pyupbit.get_current_price("KRW-BTC")
            if bp: btc_price = float(bp)
        except Exception:
            pass

        if not self.is_mock:
            try:
                balances_raw = self.upbit.get_balances()
                balances_list = self._validate_balances_response(balances_raw)
                krw = 0.0
                xrp = 0.0
                avg_buy_price = 0.0
                for b in balances_list:
                    if b["currency"] == "KRW":
                        krw = float(b["balance"]) + float(b.get("locked", 0))
                    elif b["currency"] == "XRP":
                        xrp = float(b["balance"]) + float(b.get("locked", 0))
                        avg_buy_price = float(b.get("avg_buy_price", 0.0))
                return {
                    "krw": krw,
                    "xrp": xrp,
                    "total_val": krw + (xrp * current_price),
                    "avg_buy_price": avg_buy_price,
                    "btc_price": btc_price,
                    "is_mock": False
                }
            except Exception as e:
                # 실거래 모드에서는 가상 잔고로 대체하지 않음 (손절 감시/손실 한도 계산 오작동 방지)
                raise RuntimeError(f"업비트 잔고 조회 실패: {e}")

        return {
            "krw": self.mock_krw,
            "xrp": self.mock_xrp,
            "total_val": self.mock_krw + (self.mock_xrp * current_price),
            "avg_buy_price": self.mock_avg_buy_price,
            "btc_price": btc_price or 100000000.0,
            "is_mock": True
        }

    def _get_fill(self, res, fallback_price: float, fallback_volume: float):
        """시장가 주문의 실제 체결 평균가와 체결 수량 조회"""
        import time
        uuid = res.get("uuid") if isinstance(res, dict) else None
        if not uuid:
            return fallback_price, fallback_volume
        for _ in range(5):
            time.sleep(0.5)
            try:
                order = self.upbit.get_order(uuid)
                trades = order.get("trades", []) if isinstance(order, dict) else []
                volume = sum(float(t["volume"]) for t in trades)
                funds = sum(float(t["funds"]) for t in trades)
                if volume > 0 and order.get("state") in ("done", "cancel"):
                    return funds / volume, volume
            except Exception as e:
                print(f"체결 내역 조회 실패: {e}")
        return fallback_price, fallback_volume

    def execute_order(self, decision: str, percentage: float) -> dict:
        """주문 실행 (매수/매도)"""
        price = self.get_current_price()
        
        if decision == "BUY":
            # 매수 시에는 locked가 아닌 free 잔고만 사용
            if not self.is_mock:
                try:
                    balances_raw = self.upbit.get_balances()
                    balances_list = self._validate_balances_response(balances_raw)
                    free_krw = 0.0
                    for b in balances_list:
                        if b["currency"] == "KRW":
                            free_krw = float(b["balance"])  # locked 제외한 순수 사용 가능 금액
                            break
                except Exception:
                    free_krw = 0.0
            else:
                free_krw = self.mock_krw
                
            # 수수료(0.05%)를 고려하여 실제 주문 가능 금액을 99.95%로 조정
            target_krw = free_krw * (percentage / 100.0) * 0.9995
            if target_krw < 5000:
                return {"success": False, "reason": "최소 매수 금액(5000원) 미달"}
                
            amount_to_buy = target_krw / price
            if not self.is_mock:
                try:
                    res = self.upbit.buy_market_order("KRW-XRP", target_krw)
                    if res is None or "error" in res:
                        err_msg = res["error"]["message"] if res and "error" in res else "Unknown Error (None returned)"
                        return {"success": False, "reason": err_msg}
                    fill_price, fill_volume = self._get_fill(res, price, amount_to_buy)
                    return {"success": True, "result": res, "price": fill_price, "amount": fill_volume, "total_krw": fill_price * fill_volume}
                except Exception as e:
                    return {"success": False, "reason": str(e)}
            else:
                old_xrp = self.mock_xrp
                old_avg = self.mock_avg_buy_price
                self.mock_krw -= target_krw
                self.mock_xrp += amount_to_buy
                if self.mock_xrp > 0:
                    self.mock_avg_buy_price = ((old_xrp * old_avg) + target_krw) / self.mock_xrp
                return {"success": True, "result": "MOCK_BUY_SUCCESS", "price": price, "amount": amount_to_buy, "total_krw": target_krw}
                
        elif decision == "SELL":
            # 매도 전 ALL 예약 주문 취소 (locked XRP 해방)
            self.cancel_all_orders()
            
            # 매도 시에는 free 잔고만 사용 (cancel 후 다시 조회해야 최신 free 반영)
            if not self.is_mock:
                try:
                    import time
                    time.sleep(0.3)  # 주문 취소 반영 대기
                    balances_raw = self.upbit.get_balances()
                    balances_list = self._validate_balances_response(balances_raw)
                    free_xrp = 0.0
                    for b in balances_list:
                        if b["currency"] == "XRP":
                            free_xrp = float(b["balance"])
                            break
                except Exception:
                    free_xrp = 0.0
            else:
                free_xrp = self.mock_xrp
            
            target_xrp = free_xrp * (percentage / 100.0)
            target_krw = target_xrp * price
            if target_krw < 5000:
                return {"success": False, "reason": "최소 매도 금액(5000원 상당) 미달"}
                
            if not self.is_mock:
                try:
                    res = self.upbit.sell_market_order("KRW-XRP", target_xrp)
                    if res is None or (isinstance(res, dict) and "error" in res):
                        err_msg = res["error"]["message"] if isinstance(res, dict) and "error" in res else "Unknown Error (None returned)"
                        return {"success": False, "reason": err_msg}
                    fill_price, fill_volume = self._get_fill(res, price, target_xrp)
                    return {"success": True, "result": res, "price": fill_price, "amount": fill_volume, "total_krw": fill_price * fill_volume}
                except Exception as e:
                    return {"success": False, "reason": str(e)}
            else:
                self.mock_xrp -= target_xrp
                self.mock_krw += target_krw
                return {"success": True, "result": "MOCK_SELL_SUCCESS", "price": price, "amount": target_xrp, "total_krw": target_krw}
                
        return {"success": False, "reason": "의사결정이 HOLD이거나 유효하지 않음"}

    def cancel_all_orders(self):
        """대기 중인 모든 주문(매수+매도) 취소"""
        if self.is_mock: return True
        try:
            orders = self.upbit.get_order("KRW-XRP", state="wait")
            for order in orders:
                self.upbit.cancel_order(order['uuid'])
            return True
        except Exception as e:
            print(f"업비트 주문 취소 실패: {e}")
            return False

    def check_safety_orders(self, amount: float, buy_price: float) -> bool:
        """거래소에 안전 매도 주문이 정상적으로 등록되어 있는지 확인"""
        if self.is_mock: return True
        try:
            orders = self.upbit.get_order("KRW-XRP", state="wait")
            if not orders:
                return False
            
            tp_price = pyupbit.get_tick_size(buy_price * 1.100) # 안전장치는 +10%로 상향 설정
            
            # 매도 주문('ask') 중 가격과 수량이 대략 일치하는 주문이 있는지 확인
            for order in orders:
                if order['side'] == 'ask':
                    order_price = float(order['price'])
                    order_volume = float(order['volume'])
                    
                    # 호가 단위 오차 및 수량 미세차이 고려 (가격 1% 이내, 수량 2% 이내 오차 허용)
                    if abs(order_price - tp_price) / tp_price < 0.01 and abs(order_volume - amount) / amount < 0.02:
                        return True
            return False
        except Exception as e:
            print(f"업비트 안전 주문 상태 조회 실패: {e}")
            return True # API 오류 시 중복 등록 방지를 위해 일단 True 반환

    def place_safety_orders(self, amount: float, buy_price: float):
        """매수 직후 익절(+10.0%) 지정가 매도 예약 (서버 다운 대비)
        ※ 주의: 이 주문은 하방 보호(Stop-loss)가 아니며, 
        오직 서버가 뻗었을 때 펌핑이 나오면 팔리도록 하는 상방 안전망입니다.
        진정한 하방 보호는 메인 봇과 트레일링 스탑 모니터가 시장가 청산으로 담당합니다."""
        if self.is_mock: return {"success": True, "info": "MOCK_LIMIT_PLACED"}
        
        tp_price = pyupbit.get_tick_size(buy_price * 1.100) # 안전장치는 +10%로 상향 설정
        try:
            # 지정가 매도 예약
            res = self.upbit.sell_limit_order("KRW-XRP", tp_price, amount)
            return {"success": True, "result": res}
        except Exception as e:
            print(f"업비트 안전 주문 예약 실패: {e}")
            return {"success": False, "reason": str(e)}

    def get_btc_change_rate(self) -> float:
        """비트코인 최근 1시간 변동률(%) 조회"""
        if self.is_mock: return 0.0
        try:
            df = pyupbit.get_ohlcv("KRW-BTC", interval="minute60", count=2)
            if df is not None and len(df) >= 2:
                prev_close = float(df['close'].iloc[-2])
                curr_price = float(df['close'].iloc[-1])
                return ((curr_price - prev_close) / prev_close) * 100.0
        except Exception as e:
            print(f"비트코인 변동률 조회 실패: {e}")
        return 0.0

upbit_client = UpbitClient()
