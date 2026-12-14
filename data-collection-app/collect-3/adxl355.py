"""
ADXL355（EVAL-ADXL355-PMDZ）を Raspberry Pi から SPI で使うためのドライバ
adxl345.py と同じ使い方（setup / read_fifo / close）にしてあるので、計測プログラムを使い回せる

配線（PMOD のピン → ラズパイのピン番号）
  1 CS → 24、2 MOSI → 19、3 MISO → 21、4 SCLK → 23、5 GND → 25、6 VDD(3.3V) → 17
事前に sudo raspi-config → Interface Options → SPI → Yes で SPI を有効にする
必要なもの：sudo apt install -y python3-spidev（または pip の spidev）
"""
import time

try:
    import spidev
except ImportError:  # pragma: no cover
    spidev = None

# ---- レジスタアドレス（ADXL355 データシートより）----
REG_DEVID_AD     = 0x00   # 0xAD
REG_DEVID_MST    = 0x01   # 0x1D
REG_PARTID       = 0x02   # 0xED
REG_STATUS       = 0x04   # bit2: FIFO_OVR（FIFO 溢れ）
REG_FIFO_ENTRIES = 0x05   # FIFO に溜まっている「軸ごとの」データ数（最大 96 = 32サンプル × 3軸）
REG_XDATA3       = 0x08   # X,Y,Z のデータ（0x08〜0x10 の9バイト）
REG_FIFO_DATA    = 0x11   # FIFO からの読み出し口
REG_FILTER       = 0x28   # 上位：ハイパスの設定、下位：出力レート
REG_RANGE        = 0x2C   # 測定範囲
REG_POWER_CTL    = 0x2D   # bit0: 1 = スタンバイ、0 = 計測
REG_RESET        = 0x2F   # 0x52 を書くとリセット

# 出力レート[Hz] → FILTER レジスタの下位4ビット
ODR_CODE = {4000: 0, 2000: 1, 1000: 2, 500: 3, 250: 4, 125: 5, 62.5: 6, 31.25: 7}
# 測定範囲[±g] → RANGE レジスタの値と、1LSB あたりの g
RANGE_CODE = {2: (0b01, 1 / 256000), 4: (0b10, 1 / 128000), 8: (0b11, 1 / 64000)}

SCALE_G_PER_LSB = 1 / 256000   # 既定（±2g）。setup で変えた場合は acc.scale を使う


def _to_signed20(b3, b2, b1):
    """3バイト（上位詰め）を符号付き20ビット整数に変換"""
    v = (b3 << 12) | (b2 << 4) | (b1 >> 4)
    return v - (1 << 20) if v & 0x80000 else v


class ADXL355:
    def __init__(self, bus=0, device=0, speed_hz=5_000_000):
        if spidev is None:
            raise RuntimeError("spidev がありません（sudo apt install -y python3-spidev）")
        self.spi = spidev.SpiDev()
        self.spi.open(bus, device)          # /dev/spidev0.0（CS = 24番ピン）
        self.spi.max_speed_hz = speed_hz
        self.spi.mode = 0b00
        self.rate = None
        self.scale = SCALE_G_PER_LSB
        self._pending = []                  # FIFO から読んだが3軸そろっていない分

    # ---------- 低レベル ----------
    def _write(self, reg, value):
        self.spi.xfer2([(reg << 1) | 0, value & 0xFF])

    def _read(self, reg, n=1):
        r = self.spi.xfer2([(reg << 1) | 1] + [0] * n)
        return r[1:]

    # ---------- 確認・設定 ----------
    def device_id(self):
        """(DEVID_AD, DEVID_MST, PARTID)。正しく通信できていれば (0xAD, 0x1D, 0xED)"""
        return tuple(self._read(REG_DEVID_AD, 3))

    def device_ok(self):
        return self.device_id() == (0xAD, 0x1D, 0xED)

    def setup(self, rate_hz=1000, range_g=2, use_fifo=True):
        if rate_hz not in ODR_CODE:
            raise ValueError(f"rate_hz は {sorted(ODR_CODE)} のどれか")
        if range_g not in RANGE_CODE:
            raise ValueError("range_g は 2 / 4 / 8 のどれか")
        self._write(REG_RESET, 0x52)        # いったんリセット（スタンバイになる）
        time.sleep(0.05)
        code, scale = RANGE_CODE[range_g]
        self._write(REG_RANGE, code)                    # 測定範囲
        self._write(REG_FILTER, ODR_CODE[rate_hz])      # ハイパスなし、出力レート
        self._write(REG_POWER_CTL, 0x00)                # 計測開始（温度センサも動かす）
        self.rate, self.scale = rate_hz, scale
        self._pending = []
        time.sleep(0.05)
        self.read_fifo()                                # 設定直後に溜まった分は捨てる

    def read_config(self):
        return {"RANGE": self._read(REG_RANGE)[0], "FILTER": self._read(REG_FILTER)[0], "POWER_CTL": self._read(REG_POWER_CTL)[0]}

    # ---------- 読み取り ----------
    def read_raw(self):
        """X,Y,Z を1回読む（生の整数値）"""
        d = self._read(REG_XDATA3, 9)
        return _to_signed20(*d[0:3]), _to_signed20(*d[3:6]), _to_signed20(*d[6:9])

    def read_g(self):
        x, y, z = self.read_raw()
        return x * self.scale, y * self.scale, z * self.scale

    def read_fifo(self):
        """
        FIFO に溜まっている分を全部読む。戻り値：[(x,y,z), ...]（生の整数値）と、溢れの有無
        FIFO には X,Y,Z が1軸ずつ順番に入っている。X には目印のビットがあるので、それで3軸の区切りをそろえる
        """
        status = self._read(REG_STATUS)[0]
        n = self._read(REG_FIFO_ENTRIES)[0] & 0x7F
        out = []
        if n:
            raw = self._read(REG_FIFO_DATA, 3 * n)      # FIFO_DATA は続けて読むと次々にデータが出てくる
            for i in range(0, len(raw) - 2, 3):
                b3, b2, b1 = raw[i], raw[i + 1], raw[i + 2]
                if b1 & 0x02:                           # 空の印（FIFO が空）
                    continue
                is_x = bool(b1 & 0x01)                  # X 軸の目印
                if is_x:
                    self._pending = []
                if not self._pending and not is_x:      # X から始まらないものは捨てる（区切りをそろえる）
                    continue
                self._pending.append(_to_signed20(b3, b2, b1))
                if len(self._pending) == 3:
                    out.append(tuple(self._pending))
                    self._pending = []
        return out, bool(status & 0x04)

    def close(self):
        try:
            self._write(REG_POWER_CTL, 0x01)            # スタンバイに戻す
        finally:
            self.spi.close()
