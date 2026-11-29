"""
ADXL345（GROVE I2C 三軸加速度センサ）を Raspberry Pi から使うための小さなドライバ
他のスクリプト（step1〜step3）から import して使う
"""
import time

try:
    from smbus2 import SMBus          # pip / apt の smbus2 があればこちら
except ImportError:
    from smbus import SMBus           # なければ i2c-tools 付属の smbus

# ---- レジスタアドレス（データシートより）----
REG_DEVID       = 0x00  # デバイスID（常に 0xE5）
REG_BW_RATE     = 0x2C  # 出力レート
REG_POWER_CTL   = 0x2D  # 計測開始/スタンバイ
REG_DATA_FORMAT = 0x31  # 測定レンジ・分解能
REG_DATAX0      = 0x32  # X,Y,Z のデータ（0x32〜0x37 の6バイト）
REG_FIFO_CTL    = 0x38  # FIFO の動作モード
REG_FIFO_STATUS = 0x39  # FIFO に溜まっているデータ数

DEVID_VALUE = 0xE5

# 出力レート[Hz] → BW_RATE に書く値
RATE_CODE = {3200: 0x0F, 1600: 0x0E, 800: 0x0D, 400: 0x0C, 200: 0x0B, 100: 0x0A, 50: 0x09, 25: 0x08}
# 測定レンジ[±g] → DATA_FORMAT の下位2ビット
RANGE_CODE = {2: 0b00, 4: 0b01, 8: 0b10, 16: 0b11}

FULL_RES_BIT = 0x08     # DATA_FORMAT のビット3：フル分解能（どのレンジでも約3.9mg/LSB）
MEASURE_BIT  = 0x08     # POWER_CTL のビット3：計測モード
SCALE_G_PER_LSB = 0.0039  # フル分解能時の 1LSB あたりの加速度 [g]


def _to_signed16(lo, hi):
    """リトルエンディアン2バイトを符号付き16ビット整数に変換"""
    v = lo | (hi << 8)
    return v - 65536 if v & 0x8000 else v


class ADXL345:
    def __init__(self, bus=1, address=0x53):
        self.bus = SMBus(bus)
        self.addr = address
        self.rate = None

    # ---------- 確認・設定 ----------
    def device_id(self):
        return self.bus.read_byte_data(self.addr, REG_DEVID)

    def setup(self, rate_hz=800, range_g=2, use_fifo=True):
        """センサの初期設定。設定中はスタンバイにしておき、最後に計測を開始する"""
        if rate_hz not in RATE_CODE:
            raise ValueError(f"rate_hz は {sorted(RATE_CODE)} のどれか")
        if range_g not in RANGE_CODE:
            raise ValueError("range_g は 2 / 4 / 8 / 16 のどれか")

        self.bus.write_byte_data(self.addr, REG_POWER_CTL, 0x00)                 # いったんスタンバイ
        self.bus.write_byte_data(self.addr, REG_BW_RATE, RATE_CODE[rate_hz])      # 出力レート
        self.bus.write_byte_data(self.addr, REG_DATA_FORMAT, FULL_RES_BIT | RANGE_CODE[range_g])  # レンジ・分解能
        self.bus.write_byte_data(self.addr, REG_FIFO_CTL, 0x00)                  # FIFO をリセット（バイパス）
        if use_fifo:
            # ストリームモード（0b10 << 6）：最新32個を常に保持。溜まった分をまとめて読む
            self.bus.write_byte_data(self.addr, REG_FIFO_CTL, (0b10 << 6) | 16)
        self.bus.write_byte_data(self.addr, REG_POWER_CTL, MEASURE_BIT)           # 計測開始
        self.rate = rate_hz
        time.sleep(0.05)

    def read_config(self):
        """設定が本当に書き込まれたかを読み返す"""
        return {
            "BW_RATE": self.bus.read_byte_data(self.addr, REG_BW_RATE),
            "POWER_CTL": self.bus.read_byte_data(self.addr, REG_POWER_CTL),
            "DATA_FORMAT": self.bus.read_byte_data(self.addr, REG_DATA_FORMAT),
            "FIFO_CTL": self.bus.read_byte_data(self.addr, REG_FIFO_CTL),
        }

    # ---------- 読み取り ----------
    def read_raw(self):
        """X,Y,Z を1回読む（生の整数値）。6バイトを1回でまとめて読むのが重要"""
        d = self.bus.read_i2c_block_data(self.addr, REG_DATAX0, 6)
        return _to_signed16(d[0], d[1]), _to_signed16(d[2], d[3]), _to_signed16(d[4], d[5])

    def read_g(self):
        x, y, z = self.read_raw()
        return x * SCALE_G_PER_LSB, y * SCALE_G_PER_LSB, z * SCALE_G_PER_LSB

    def fifo_count(self):
        return self.bus.read_byte_data(self.addr, REG_FIFO_STATUS) & 0x3F

    def read_fifo(self):
        """FIFO に溜まっている分を全部読む。戻り値：[(x,y,z), ...]（生の整数値）と、溢れの可能性フラグ"""
        n = self.fifo_count()
        out = [self.read_raw() for _ in range(n)]   # 1回読むごとに FIFO から1個取り出される
        return out, n >= 32

    def close(self):
        try:
            self.bus.write_byte_data(self.addr, REG_POWER_CTL, 0x00)  # スタンバイに戻す
        finally:
            self.bus.close()
