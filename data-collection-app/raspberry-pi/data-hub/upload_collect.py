"""
collect.py（中西）の export の zip を、Backend に取り込む

使い方（Mac のターミナルで、サーバを動かした状態で）：
  python upload_collect.py export_kanato_20261129_120000.zip
  python upload_collect.py export_kanato_20261129_120000.zip --url http://192.168.11.12:8000
  python upload_collect.py windows.csv --user kanato        windows.csv だけを送るとき
"""
import argparse
import json
import os
import urllib.error
import urllib.parse
import urllib.request

p = argparse.ArgumentParser()
p.add_argument("file", help="export の zip、または windows.csv")
p.add_argument("--url", default="http://localhost:8000", help="サーバのアドレス")
p.add_argument("--user", help="windows.csv だけを送るときの利用者ID")
a = p.parse_args()

name = os.path.basename(a.file)
q = {"filename": name}
if a.user:
    q["user_id"] = a.user
with open(a.file, "rb") as f:
    data = f.read()
req = urllib.request.Request(f"{a.url}/api/v1/collect/upload?{urllib.parse.urlencode(q)}", data=data,
                             headers={"Content-Type": "application/octet-stream"}, method="POST")
try:
    with urllib.request.urlopen(req, timeout=120) as res:
        body = json.loads(res.read())
except urllib.error.HTTPError as e:
    raise SystemExit(f"取り込めませんでした（{e.code}）：{e.read().decode('utf-8', 'ignore')}")
except urllib.error.URLError as e:
    raise SystemExit(f"サーバにつながりません：{e.reason}（サーバが動いているか、--url を確認）")
for r in body["results"]:
    print(f"{r['user_id']}：新しく保存 {r['added']} 件、すでにあった {r['duplicates']} 件"
          + (f"、読めなかった行 {r['skipped_rows']} 件" if r["skipped_rows"] else "")
          + f"（{', '.join(r['days'])}）")