"""Fake Gemini for local testing: answers generateContent with fixed replies, picked by what the prompt asks for
(car from a photo, odometer, photo inspection report, dealer ad, trade-in message). No photo is looked at.
    python tools/dev/fake_gemini.py"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dev_env as E  # noqa: E402

CAR = {"make": "Toyota", "model": "Corolla", "years": [2019, 2022], "trim": None, "body": "sedan", "confidence": 0.86,
       "note": "باين من الشبكة والفوانيس إنها كورولا الشكل الجديد"}
ODO = {"value": 78000, "unit": "km", "confidence": 0.9}
INSPECT = {
    "make": "Toyota", "model": "Corolla", "years": [2019, 2022], "trim": None, "confidence": 0.85, "km": 78000,
    "areas": {"body": {"score": 7.5, "note": "خدش خفيف في الباب الخلفي"}, "interior": {"score": 8.5, "note": "الفرش نضيف"},
              "tyres": {"score": 7, "note": "الكاوتش محتاج يتغير قريب"}, "lights": {"score": 9, "note": "الفوانيس سليمة"}},
    "score": 8,
    "summary": "العربية نضيفة من بره وجوه، في خدش خفيف في الباب الخلفي اليمين. الكاوتش قرب يخلص.",
    "defects": [{"area": "body", "what": "خدش خفيف في الباب الخلفي اليمين", "severity": "light", "photo": 1},
                {"area": "tyres", "what": "الكاوتش الأمامي ممسوح شوية", "severity": "medium", "photo": 2}],
    "missing": ["صورة للعداد"],
}
AD = {"title": "تويوتا كورولا 2021 Elite فابريكا بالكامل",
      "text": "✅ العداد 78 ألف كم\n✅ فابريكا بالكامل\n✅ موتور وفتيس فابريكا\n✅ شاشة وكاميرا خلفية\n"
              "✅ السعر المطلوب: 1,150,000 جنيه قابل للتفاوض البسيط\n✅ للجادين فقط"}
TRADE = {"text": "أهلاً يا باشا\nعندي كورولا 2021 ماشية 78 ألف، فابريكا بالكامل.\nوعربيتك إلنترا 2020 ماشية 95 ألف وفيها رش باب.\n"
                 "الفرق 320,000 جنيه تدفعهم إنت، عشان الموديل أحدث والعداد أقل والحالة أنضف.\nلو مناسبك تعالى عاين العربية."}


def reply(prompt: str):
    # matched on each prompt's opening words: the inspection prompt also mentions the odometer
    p = prompt.lower()
    for start, out in (("you are an experienced used-car inspector", INSPECT), ("you write used-car ads", AD),
                       ("two egyptian used-car traders", TRADE), ("read the car's odometer", ODO),
                       ("you are helping a used-car trader", CAR)):
        if start in p:
            return out
    return "ok"


class Gemini(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write(f"[gemini] {self.command} {urlparse(self.path).path}\n")

    def _send(self, status: int, body):
        data = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if urlparse(self.path).path.endswith("/models"):
            return self._send(200, {"models": [{"name": "models/gemini-3.6-flash", "supportedGenerationMethods": ["generateContent"]}]})
        self._send(404, {"error": {"message": "not here"}})

    def do_POST(self):
        if not urlparse(self.path).path.endswith(":generateContent"):
            return self._send(404, {"error": {"message": "not here"}})
        n = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._send(400, {"error": {"message": "bad JSON"}})
        parts = ((body.get("contents") or [{}])[0].get("parts")) or []
        prompt = " ".join(p.get("text", "") for p in parts if isinstance(p, dict))
        out = reply(prompt)
        text = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
        self._send(200, {"candidates": [{"content": {"role": "model", "parts": [{"text": text}]}, "finishReason": "STOP"}]})


if __name__ == "__main__":
    print(f"fake gemini on {E.GEMINI_PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", E.GEMINI_PORT), Gemini).serve_forever()
