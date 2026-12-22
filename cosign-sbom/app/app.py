"""App mínima: lo importante de la demo es la imagen, no el código."""
import os

from flask import Flask, jsonify

app = Flask(__name__)
VERSION = os.environ.get("APP_VERSION", "1.0.0")


@app.get("/")
def index():
    return jsonify(app="tienda", version=VERSION)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
