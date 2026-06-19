from flask import Flask, request, jsonify, render_template
from PIL import Image
import os, re, json, uuid, time, tempfile
from datetime import datetime, timezone

app = Flask(__name__, template_folder='.')
# Recarrega o index.html sem precisar reiniciar o servidor ao editá-lo.
app.config['TEMPLATES_AUTO_RELOAD'] = True

STATIC_DIR = 'static'
TILES_DIR = os.path.join(STATIC_DIR, 'tiles')
WAYPOINTS_FILE = os.path.join(STATIC_DIR, 'waypoints.json')
TILES_META_FILE = os.path.join(STATIC_DIR, 'tiles_meta.json')

# Nome de tile válido: "X,Z.png" (coordenada de região, X/Z podem ser negativos)
TILE_PATTERN = re.compile(r'^-?\d+,-?\d+\.png$')

os.makedirs(TILES_DIR, exist_ok=True)


# --------------------------------------------------------------------------- #
# Utilidades de escrita atômica (evita corromper arquivos com uploads/edições
# simultâneas: escreve em um temporário e troca de uma vez com os.replace).
# --------------------------------------------------------------------------- #
def _write_json_atomic(path, data):
    d = os.path.dirname(path) or '.'
    fd, tmp = tempfile.mkstemp(dir=d, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _save_image_atomic(img, path):
    d = os.path.dirname(path) or '.'
    fd, tmp = tempfile.mkstemp(dir=d, suffix='.png')
    os.close(fd)
    try:
        img.save(tmp, 'PNG')
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def _load_json(path, default):
    if not os.path.exists(path):
        return default
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return default


def _load_meta():
    return _load_json(TILES_META_FILE, {})


def _load_waypoints():
    """Carrega os waypoints e migra registros antigos (sem id/categoria)."""
    wps = _load_json(WAYPOINTS_FILE, [])
    changed = False
    for wp in wps:
        if 'id' not in wp:
            wp['id'] = uuid.uuid4().hex
            changed = True
        if 'categoria' not in wp:
            wp['categoria'] = 'outro'
            changed = True
    if changed:
        _write_json_atomic(WAYPOINTS_FILE, wps)
    return wps


# --------------------------------------------------------------------------- #
# Rotas
# --------------------------------------------------------------------------- #
@app.route('/')
def index():
    return render_template('index.html')


@app.route('/tiles_list')
def tiles_list():
    tiles = [f for f in os.listdir(TILES_DIR) if TILE_PATTERN.match(f)]
    return jsonify(tiles)


@app.route('/tiles_meta')
def tiles_meta():
    return jsonify(_load_meta())


@app.route('/upload', methods=['POST'])
def upload():
    """
    Recebe vários PNGs de tiles e funde com o mapa central (Opção C — frescor
    por região):

      • Sempre faz a *união* das áreas exploradas (composição alpha).
      • Na sobreposição, vence quem tem o dado mais novo no jogo (mtime do
        arquivo de origem). Se o upload é mais novo, ele vai por cima; se é
        mais antigo, ele só preenche o que o mapa atual ainda não tinha.
      • Guarda metadados por tile (quem enviou / quando) em tiles_meta.json.

    Robustez: valida o nome, ignora imagens totalmente transparentes,
    normaliza tamanhos divergentes e grava de forma atômica.
    """
    contributor = (request.form.get('contributor') or 'Anônimo').strip()[:40] or 'Anônimo'
    try:
        mtimes = json.loads(request.form.get('mtimes') or '{}')
    except (json.JSONDecodeError, TypeError):
        mtimes = {}

    meta = _load_meta()
    arquivos = request.files.getlist('map_files')
    now_ms = int(time.time() * 1000)
    salvos, ignorados = 0, 0

    for f in arquivos:
        filename = os.path.basename(f.filename or '')
        if not TILE_PATTERN.match(filename):
            ignorados += 1
            continue

        try:
            img_nova = Image.open(f).convert('RGBA')
        except Exception:
            ignorados += 1
            continue

        # Upload totalmente transparente não agrega nada.
        if img_nova.getbbox() is None:
            ignorados += 1
            continue

        destino = os.path.join(TILES_DIR, filename)
        incoming_mtime = int(mtimes.get(filename, now_ms))
        info = meta.get(filename, {})
        stored_mtime = int(info.get('mtime', 0))

        if os.path.exists(destino):
            try:
                img_base = Image.open(destino).convert('RGBA')
            except Exception:
                img_base = None

            if img_base is None:
                final = img_nova
                winner, win_label = contributor, incoming_mtime
            else:
                if img_base.size != img_nova.size:
                    img_nova = img_nova.resize(img_base.size)
                if incoming_mtime >= stored_mtime:
                    # Dado novo vence a sobreposição.
                    final = Image.alpha_composite(img_base, img_nova)
                    winner = contributor
                else:
                    # Dado antigo: só preenche o que faltava no mapa atual.
                    final = Image.alpha_composite(img_nova, img_base)
                    winner = info.get('contributor', contributor)
        else:
            final = img_nova
            winner = contributor

        _save_image_atomic(final, destino)
        meta[filename] = {
            'mtime': max(stored_mtime, incoming_mtime),
            'contributor': winner,
            'updatedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        }
        salvos += 1

    _write_json_atomic(TILES_META_FILE, meta)
    return jsonify({'status': 'sucesso', 'salvos': salvos, 'ignorados': ignorados})


@app.route('/waypoints', methods=['GET', 'POST', 'PUT', 'DELETE'])
def handle_waypoints():
    wps = _load_waypoints()

    if request.method == 'POST':
        data = request.json or {}
        wp = {
            'id': uuid.uuid4().hex,
            'nome': (data.get('nome') or 'Sem nome').strip()[:60] or 'Sem nome',
            'blockX': int(data.get('blockX', 0)),
            'blockZ': int(data.get('blockZ', 0)),
            'categoria': data.get('categoria') or 'outro',
            'contributor': (data.get('contributor') or 'Anônimo').strip()[:40] or 'Anônimo',
            'createdAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
        }
        wps.append(wp)
        _write_json_atomic(WAYPOINTS_FILE, wps)
        return jsonify(wp)

    if request.method == 'PUT':
        data = request.json or {}
        wid = data.get('id')
        for wp in wps:
            if wp.get('id') == wid:
                if 'nome' in data:
                    wp['nome'] = (data['nome'] or wp['nome']).strip()[:60]
                if 'categoria' in data:
                    wp['categoria'] = data['categoria'] or 'outro'
                if 'blockX' in data:
                    wp['blockX'] = int(data['blockX'])
                if 'blockZ' in data:
                    wp['blockZ'] = int(data['blockZ'])
                _write_json_atomic(WAYPOINTS_FILE, wps)
                return jsonify(wp)
        return jsonify({'status': 'nao_encontrado'}), 404

    if request.method == 'DELETE':
        data = request.json or {}
        wid, nome = data.get('id'), data.get('nome')
        antes = len(wps)
        if wid:
            wps = [w for w in wps if w.get('id') != wid]
        elif nome:  # compatibilidade com clientes antigos
            wps = [w for w in wps if w.get('nome') != nome]
        _write_json_atomic(WAYPOINTS_FILE, wps)
        return jsonify({'status': 'sucesso', 'removidos': antes - len(wps)})

    return jsonify(wps)


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=False)
