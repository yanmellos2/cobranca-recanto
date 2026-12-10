import os
import json
import re
from datetime import datetime
from flask import Flask, render_template, request, jsonify, session
from pymongo import MongoClient

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'chave_secreta_recanto_das_rosas_2026')

SENHA_ACESSO = os.environ.get('SENHA_ACESSO', 'recantovca')

# Conexão com o MongoDB Atlas
MONGO_URI = os.environ.get(
    'MONGO_URI',
    'mongodb+srv://yanmello145_db_user:recantovca@sistemavendas.ib0njql.mongodb.net/?retryWrites=true&w=majority'
)

client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
db = client['cobranca_associacao']
colecao_dados = db['sistema']

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
HTML_ORIGINAL = os.path.join(BASE_DIR, 'code (4).html')

DEFAULT_MSG_TEMPLATE = """Olá *{nome}*, tudo bem?
Aqui é da *Associação Recanto das Rosas*.

Segue o detalhamento da taxa referente ao(s) seu(s) lote(s):
• *Lote(s):* {lotes}
• *Área Total:* {area} m²
• *Valor Total:* {valor}

*Chave PIX (CNPJ):* {pix}

Por favor, envie o comprovante por aqui assim que realizar o pagamento. Qualquer dúvida estamos à disposição!"""


def extrair_base_do_html():
    if os.path.exists(HTML_ORIGINAL):
        with open(HTML_ORIGINAL, 'r', encoding='utf-8') as f:
            conteudo = f.read()
        match = re.search(r'const BASE_ASSOCIADOS\s*=\s*(\[\{.*?\}\]);', conteudo, re.DOTALL)
        if match:
            try:
                return json.loads(match.group(1))
            except Exception as e:
                print(f"Erro ao converter JSON do HTML: {e}")
    return []


def carregar_dados():
    doc = colecao_dados.find_one({"_id": "principal"})
    if not doc:
        arquivo_antigo = os.path.join(
            os.environ.get('LOCALAPPDATA', os.path.expanduser('~')),
            'cobranca_recanto',
            'dados_cobranca.json'
        )
        if os.path.exists(arquivo_antigo):
            with open(arquivo_antigo, 'r', encoding='utf-8') as f:
                dados_antigos = json.load(f)
            salvar_dados(dados_antigos)
            return dados_antigos

        base = extrair_base_do_html()
        dados_iniciais = {
            "config": {
                "valorM2": 0.02,
                "chavePix": "50.880.311/0001-60",
                "mensagemTemplate": DEFAULT_MSG_TEMPLATE
            },
            "associados": base
        }
        salvar_dados(dados_iniciais)
        return dados_iniciais

    doc.pop("_id", None)
    return doc


def salvar_dados(dados):
    dados_limpos = {k: v for k, v in dados.items() if k != "_id"}
    colecao_dados.replace_one(
        {"_id": "principal"},
        {"_id": "principal", **dados_limpos},
        upsert=True
    )


def normalizar_telefone(raw):
    digits = re.sub(r'\D', '', str(raw or ''))
    if digits.startswith('55') and len(digits) >= 12:
        digits = digits[2:]
    if len(digits) == 10 and digits[2] in ['6', '7', '8', '9']:
        digits = digits[:2] + '9' + digits[2:]
    if len(digits) == 11 and digits[2] == '9' and len(set(digits)) > 1:
        return digits
    return ''


def formatar_telefone_display(digits):
    if len(digits) == 11:
        return f"({digits[:2]}) {digits[2:7]}-{digits[7:]}"
    return digits


@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        return jsonify({"ok": True}), 200
    if not session.get('autenticado'):
        return render_template('index.html', autenticado=False)
    return render_template('index.html', autenticado=True)


@app.route('/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    if data.get('senha') == SENHA_ACESSO:
        session['autenticado'] = True
        return jsonify({"ok": True})
    return jsonify({"ok": False, "erro": "Senha incorreta. Tente novamente."}), 401


@app.route('/logout', methods=['POST'])
def logout():
    session.pop('autenticado', None)
    return jsonify({"ok": True})


@app.route('/api/dados', methods=['GET'])
def api_get_dados():
    if not session.get('autenticado'):
        return jsonify({"erro": "Não autorizado"}), 401
    return jsonify(carregar_dados())


@app.route('/api/config', methods=['POST'])
def api_salvar_config():
    if not session.get('autenticado'):
        return jsonify({"erro": "Não autorizado"}), 401
    body = request.get_json()
    dados = carregar_dados()
    dados['config']['valorM2'] = float(body.get('valorM2', 0.02))
    dados['config']['chavePix'] = body.get('chavePix', '').strip() or '50.880.311/0001-60'
    dados['config']['mensagemTemplate'] = body.get('mensagemTemplate', DEFAULT_MSG_TEMPLATE)
    salvar_dados(dados)
    return jsonify({"ok": True, "config": dados['config']})


@app.route('/api/config/restaurar-mensagem', methods=['POST'])
def api_restaurar_mensagem():
    if not session.get('autenticado'):
        return jsonify({"erro": "Não autorizado"}), 401
    dados = carregar_dados()
    dados['config']['mensagemTemplate'] = DEFAULT_MSG_TEMPLATE
    salvar_dados(dados)
    return jsonify({"ok": True, "mensagemTemplate": DEFAULT_MSG_TEMPLATE})


@app.route('/api/associados', methods=['POST'])
def api_criar_associado():
    if not session.get('autenticado'):
        return jsonify({"erro": "Não autorizado"}), 401
    body = request.get_json()
    dados = carregar_dados()

    nome = str(body.get('nome', '')).strip().upper()
    lotes = str(body.get('lotes', '')).strip()
    area = float(body.get('area', 0))
    tel_raw = str(body.get('tel', '')).strip()
    tel_digits = normalizar_telefone(tel_raw)

    novo_id = int(datetime.now().timestamp() * 1000)
    novo_assoc = {
        "id": novo_id,
        "isNew": True,
        "nome": nome,
        "lotes": lotes,
        "lotes_original": lotes,
        "area": area,
        "area_original": area,
        "area_sistema": area,
        "origem_lote": "Cadastro Manual",
        "tel_digits": tel_digits,
        "tel_original": tel_digits,
        "tel_display": formatar_telefone_display(tel_digits) if tel_digits else tel_raw,
        "situacao": "Cadastrado Manualmente",
        "enviado": False,
        "excluido": False
    }

    dados['associados'].insert(0, novo_assoc)
    salvar_dados(dados)
    return jsonify({"ok": True, "associado": novo_assoc})


@app.route('/api/associados/<int:assoc_id>', methods=['PATCH'])
def api_atualizar_associado(assoc_id):
    if not session.get('autenticado'):
        return jsonify({"erro": "Não autorizado"}), 401
    body = request.get_json()
    dados = carregar_dados()

    for a in dados['associados']:
        if a['id'] == assoc_id:
            if 'lotes_original' not in a:
                a['lotes_original'] = a['lotes']
            if 'area_original' not in a:
                a['area_original'] = a['area']
            if 'tel_original' not in a:
                a['tel_original'] = a['tel_digits']

            if 'lotes' in body:
                a['lotes'] = str(body['lotes']).strip()
            if 'area' in body:
                a['area'] = float(body['area'])
            if 'telefone' in body:
                clean = normalizar_telefone(body['telefone'])
                a['tel_digits'] = clean
                a['tel_display'] = formatar_telefone_display(clean) if clean else body['telefone']
            if 'enviado' in body:
                a['enviado'] = bool(body['enviado'])
            if 'excluido' in body:
                a['excluido'] = bool(body['excluido'])
            if body.get('desfazer'):
                a['lotes'] = a['lotes_original']
                a['area'] = a['area_original']
                a['tel_digits'] = a['tel_original']
                a['tel_display'] = formatar_telefone_display(a['tel_original'])

            salvar_dados(dados)
            return jsonify({"ok": True, "associado": a})

    return jsonify({"erro": "Associado não encontrado"}), 404


@app.route('/api/associados/<int:assoc_id>', methods=['DELETE'])
def api_deletar_associado(assoc_id):
    if not session.get('autenticado'):
        return jsonify({"erro": "Não autorizado"}), 401
    dados = carregar_dados()
    dados['associados'] = [a for a in dados['associados'] if a['id'] != assoc_id]
    salvar_dados(dados)
    return jsonify({"ok": True})


@app.route('/api/backup/importar', methods=['POST'])
def api_importar_backup():
    if not session.get('autenticado'):
        return jsonify({"erro": "Não autorizado"}), 401
    body = request.get_json()
    if 'associados' in body and 'config' in body:
        salvar_dados(body)
        return jsonify({"ok": True})
    return jsonify({"erro": "Formato de backup inválido"}), 400


if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    app.run(host='0.0.0.0', port=port, debug=False)
