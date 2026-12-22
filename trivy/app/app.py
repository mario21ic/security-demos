"""App mínima para la demo de Trivy. Lo que importa es la imagen, no el código."""
import os
import platform

import flask
from flask import Flask, jsonify

app = Flask(__name__)


@app.route("/")
def index():
    return jsonify(
        mensaje="Hola desde la demo de Trivy",
        python=platform.python_version(),
        flask=flask.__version__,
        usuario=os.getuid(),
    )


@app.route("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5030)
