from flask import Flask, request, jsonify, render_template
from PIL import Image
import os, json

app = Flask(__name__, template_folder='.')
TILES_DIR = 'static/tiles'
WAYPOINTS_FILE = 'static/waypoints.json'

# Cria a pasta para os mapas e o arquivo de waypoints se não existirem
os.makedirs(TILES_DIR, exist_ok=True)
if not os.path.exists(WAYPOINTS_FILE):
    with open(WAYPOINTS_FILE, 'w', encoding='utf-8') as f:
        json.dump([], f)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/tiles_list')
def tiles_list():
    tiles = [f for f in os.listdir(TILES_DIR) if f.endswith('.png')]
    return jsonify(tiles)

@app.route('/upload', methods=['POST'])
def upload():
    arquivos = request.files.getlist('map_files')
    for f in arquivos:
        filename = os.path.basename(f.filename)
        if not filename.endswith('.png'): continue

        caminho_salvar = os.path.join(TILES_DIR, filename)
        img_nova = Image.open(f).convert("RGBA")

        if os.path.exists(caminho_salvar):
            img_base = Image.open(caminho_salvar).convert("RGBA")
            img_mesclada = Image.alpha_composite(img_base, img_nova)
            img_mesclada.save(caminho_salvar)
        else:
            img_nova.save(caminho_salvar)
            
    return jsonify({"status": "sucesso"})

# Rota para Ler, Criar e Apagar Waypoints
@app.route('/waypoints', methods=['GET', 'POST', 'DELETE'])
def handle_waypoints():
    if request.method == 'POST':
        novo_wp = request.json
        with open(WAYPOINTS_FILE, 'r', encoding='utf-8') as f:
            waypoints = json.load(f)
        waypoints.append(novo_wp)
        with open(WAYPOINTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(waypoints, f, ensure_ascii=False, indent=4)
        return jsonify({"status": "sucesso"})
        
    elif request.method == 'DELETE':
        nome_remover = request.json.get('nome')
        with open(WAYPOINTS_FILE, 'r', encoding='utf-8') as f:
            waypoints = json.load(f)
        
        # Filtra a lista, removendo o waypoint com o nome recebido
        waypoints = [wp for wp in waypoints if wp.get('nome') != nome_remover]
        
        with open(WAYPOINTS_FILE, 'w', encoding='utf-8') as f:
            json.dump(waypoints, f, ensure_ascii=False, indent=4)
        return jsonify({"status": "sucesso"})
        
    else:
        with open(WAYPOINTS_FILE, 'r', encoding='utf-8') as f:
            waypoints = json.load(f)
        return jsonify(waypoints)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)