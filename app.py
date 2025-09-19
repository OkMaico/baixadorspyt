# app.py - Backend Flask para Music Downloader
# Desenvolvido por Michael

from flask import Flask, request, jsonify, send_file, send_from_directory
from flask_cors import CORS
import subprocess
import os
import json
import re
from pathlib import Path
import threading
import uuid
from datetime import datetime
import time
import glob

app = Flask(__name__, static_folder='static')
CORS(app)  # Permite requisições do frontend

# Configurações
DOWNLOAD_FOLDER = 'downloads'
if not os.path.exists(DOWNLOAD_FOLDER):
    os.makedirs(DOWNLOAD_FOLDER)

# Armazena o status dos downloads
download_status = {}

def clean_filename(filename):
    """Remove caracteres inválidos do nome do arquivo"""
    return re.sub(r'[<>:"/\\|?*]', '', filename)

def get_latest_file(folder, before_time):
    """Encontra o arquivo mais recente criado após um determinado tempo"""
    files = glob.glob(os.path.join(folder, '*'))
    latest_files = [f for f in files if os.path.getctime(f) > before_time]
    if latest_files:
        return max(latest_files, key=os.path.getctime)
    return None

def download_youtube(url, format_type, quality, download_id):
    """Baixa do YouTube usando yt-dlp"""
    try:
        download_status[download_id]['status'] = 'downloading'
        download_status[download_id]['message'] = 'Iniciando download do YouTube...'
        
        # Marca o tempo antes do download
        before_download = time.time()
        
        # Cria um nome temporário para o arquivo
        temp_name = f"youtube_{download_id}"
        output_template = os.path.join(DOWNLOAD_FOLDER, f"{temp_name}.%(ext)s")
        
        if format_type == 'mp3':
            cmd = [
                'yt-dlp',
                '-x',  # Extrair áudio
                '--audio-format', 'mp3',
                '--audio-quality', '0',  # Melhor qualidade (0 = melhor, 9 = pior)
                '-o', output_template,
                '--no-playlist',
                url  # Removido --progress pois pode causar problemas
            ]
        elif format_type == 'mp4':
            cmd = [
                'yt-dlp',
                '-f', 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best',
                '-o', output_template,
                '--no-playlist',
                url
            ]
        else:  # best
            cmd = [
                'yt-dlp',
                '-f', 'best',
                '-o', output_template,
                '--no-playlist',
                url
            ]
        
        print(f"Executando comando: {' '.join(cmd)}")
        
        # Executa o download
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            universal_newlines=True,
            bufsize=1
        )
        
        # Monitora o progresso
        for line in process.stdout:
            print(f"yt-dlp: {line.strip()}")
            
            # Extrai progresso
            if '[download]' in line:
                if '% of' in line or 'ETA' in line:
                    match = re.search(r'(\d+\.?\d*)%', line)
                    if match:
                        progress = float(match.group(1))
                        download_status[download_id]['progress'] = progress
                        download_status[download_id]['message'] = f'Baixando... {progress:.1f}%'
                elif 'Destination:' in line:
                    download_status[download_id]['message'] = 'Salvando arquivo...'
                elif 'has already been downloaded' in line:
                    download_status[download_id]['message'] = 'Arquivo já existe, recuperando...'
            elif '[ExtractAudio]' in line:
                download_status[download_id]['message'] = 'Convertendo para MP3...'
                download_status[download_id]['progress'] = 90
            elif '[Merger]' in line:
                download_status[download_id]['message'] = 'Mesclando áudio e vídeo...'
                download_status[download_id]['progress'] = 85
        
        process.wait()
        
        if process.returncode == 0:
            # Procura o arquivo criado
            time.sleep(0.5)  # Pequena pausa para garantir que o arquivo foi escrito
            
            # Procura arquivos que começam com o temp_name
            pattern = os.path.join(DOWNLOAD_FOLDER, f"{temp_name}.*")
            files = glob.glob(pattern)
            
            if not files:
                # Se não encontrou com o nome temporário, procura o arquivo mais recente
                latest_file = get_latest_file(DOWNLOAD_FOLDER, before_download)
                if latest_file:
                    files = [latest_file]
            
            if files:
                downloaded_file = files[0]
                
                # Obtém o título real do vídeo
                try:
                    title_cmd = ['yt-dlp', '--get-title', url]
                    title_result = subprocess.run(title_cmd, capture_output=True, text=True)
                    if title_result.returncode == 0:
                        title = clean_filename(title_result.stdout.strip())
                        # Renomeia o arquivo
                        ext = os.path.splitext(downloaded_file)[1]
                        new_name = os.path.join(DOWNLOAD_FOLDER, f"{title}{ext}")
                        if os.path.exists(downloaded_file):
                            if os.path.exists(new_name):
                                os.remove(new_name)
                            os.rename(downloaded_file, new_name)
                            downloaded_file = new_name
                except:
                    pass
                
                download_status[download_id]['status'] = 'completed'
                download_status[download_id]['message'] = 'Download concluído!'
                download_status[download_id]['file'] = downloaded_file
                download_status[download_id]['filename'] = os.path.basename(downloaded_file)
                download_status[download_id]['progress'] = 100
                print(f"Download concluído: {downloaded_file}")
            else:
                raise Exception("Arquivo baixado não encontrado")
        else:
            stderr_output = process.stderr.read() if process.stderr else ""
            raise Exception(f"Erro no yt-dlp: {stderr_output}")
            
    except Exception as e:
        print(f"Erro no download: {str(e)}")
        download_status[download_id]['status'] = 'error'
        download_status[download_id]['message'] = f'Erro: {str(e)}'

def download_spotify(url, format_type, quality, download_id):
    """Baixa do Spotify usando spotdl"""
    try:
        download_status[download_id]['status'] = 'downloading'
        download_status[download_id]['message'] = 'Iniciando download do Spotify...'
        
        # Marca o tempo antes do download
        before_download = time.time()
        
        # Limpa a URL do Spotify (remove parâmetros desnecessários)
        if '?' in url:
            url = url.split('?')[0]
        
        # Configuração do spotdl - verifica se já tem 'k' no final
        if not quality.endswith('k'):
            bitrate = f'{quality}k'
        else:
            bitrate = quality
            
        cmd = [
            'spotdl',
            'download',
            url,
            '--output', DOWNLOAD_FOLDER,
            '--format', format_type,
            '--bitrate', bitrate
        ]
        
        print(f"Executando comando: {' '.join(cmd)}")
        
        # Executa o download
        process = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            universal_newlines=True,
            bufsize=1
        )
        
        # Monitora o progresso
        for line in process.stdout:
            print(f"spotdl: {line.strip()}")
            
            if 'Searching' in line:
                download_status[download_id]['message'] = 'Procurando música...'
                download_status[download_id]['progress'] = 20
            elif 'Found' in line:
                download_status[download_id]['message'] = 'Música encontrada...'
                download_status[download_id]['progress'] = 40
            elif 'Downloading' in line or 'download' in line.lower():
                download_status[download_id]['message'] = 'Baixando música...'
                download_status[download_id]['progress'] = 60
                # Tenta extrair porcentagem se disponível
                match = re.search(r'(\d+\.?\d*)%', line)
                if match:
                    progress = float(match.group(1))
                    download_status[download_id]['progress'] = 60 + (progress * 0.3)
            elif 'Converting' in line or 'Embedding' in line:
                download_status[download_id]['message'] = 'Processando metadados...'
                download_status[download_id]['progress'] = 90
            elif 'Downloaded' in line or 'complete' in line.lower():
                download_status[download_id]['progress'] = 95
        
        process.wait()
        
        if process.returncode == 0:
            # Procura o arquivo criado
            time.sleep(0.5)
            
            # Procura o arquivo mais recente
            latest_file = get_latest_file(DOWNLOAD_FOLDER, before_download)
            
            if latest_file:
                download_status[download_id]['status'] = 'completed'
                download_status[download_id]['message'] = 'Download concluído!'
                download_status[download_id]['file'] = latest_file
                download_status[download_id]['filename'] = os.path.basename(latest_file)
                download_status[download_id]['progress'] = 100
                print(f"Download concluído: {latest_file}")
            else:
                # Se não encontrou arquivo novo, pode ser que já existia
                files = glob.glob(os.path.join(DOWNLOAD_FOLDER, f"*.{format_type}"))
                if files:
                    latest_file = max(files, key=os.path.getctime)
                    download_status[download_id]['status'] = 'completed'
                    download_status[download_id]['message'] = 'Download concluído!'
                    download_status[download_id]['file'] = latest_file
                    download_status[download_id]['filename'] = os.path.basename(latest_file)
                    download_status[download_id]['progress'] = 100
                else:
                    raise Exception("Arquivo baixado não encontrado")
        else:
            raise Exception("Erro no spotdl. Verifique se o link está correto e se o spotdl está configurado.")
            
    except Exception as e:
        print(f"Erro no download: {str(e)}")
        download_status[download_id]['status'] = 'error'
        download_status[download_id]['message'] = f'Erro: {str(e)}'

@app.route('/')
def index():
    """Serve a página HTML"""
    return send_from_directory('static', 'index.html')

@app.route('/api/download', methods=['POST'])
def start_download():
    """Inicia o download"""
    try:
        data = request.json
        url = data.get('url')
        platform = data.get('platform')
        format_type = data.get('format', 'mp3')
        quality = data.get('quality', '320')
        
        print(f"\n=== Nova requisição de download ===")
        print(f"URL: {url}")
        print(f"Plataforma: {platform}")
        print(f"Formato: {format_type}")
        print(f"Qualidade: {quality}")
        
        # Validação básica
        if not url:
            return jsonify({'error': 'URL é obrigatória'}), 400
        
        # Validação de URL do YouTube
        if platform == 'youtube':
            if not ('youtube.com' in url or 'youtu.be' in url):
                return jsonify({'error': 'URL do YouTube inválida'}), 400
        
        # Validação de URL do Spotify
        if platform == 'spotify':
            if not 'spotify.com' in url:
                return jsonify({'error': 'URL do Spotify inválida'}), 400
            # Verifica se é um link válido do Spotify
            if not any(x in url for x in ['/track/', '/album/', '/playlist/', '/artist/']):
                return jsonify({'error': 'Link do Spotify deve ser de uma música, álbum, playlist ou artista'}), 400
        
        # Gera ID único para este download
        download_id = str(uuid.uuid4())
        
        # Inicializa status
        download_status[download_id] = {
            'id': download_id,
            'status': 'preparing',
            'message': 'Preparando download...',
            'progress': 0,
            'started_at': datetime.now().isoformat()
        }
        
        # Inicia download em thread separada
        if platform == 'youtube':
            thread = threading.Thread(
                target=download_youtube,
                args=(url, format_type, quality, download_id)
            )
        else:
            thread = threading.Thread(
                target=download_spotify,
                args=(url, format_type, quality, download_id)
            )
        
        thread.daemon = True
        thread.start()
        
        return jsonify({
            'download_id': download_id,
            'message': 'Download iniciado'
        })
        
    except Exception as e:
        print(f"Erro ao iniciar download: {str(e)}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/status/<download_id>')
def get_status(download_id):
    """Retorna o status do download"""
    if download_id in download_status:
        return jsonify(download_status[download_id])
    else:
        return jsonify({'error': 'Download não encontrado'}), 404

@app.route('/api/download-file/<download_id>')
def download_file(download_id):
    """Baixa o arquivo quando estiver pronto"""
    if download_id not in download_status:
        return jsonify({'error': 'Download não encontrado'}), 404
    
    status = download_status[download_id]
    
    if status['status'] != 'completed':
        return jsonify({'error': 'Download ainda não concluído'}), 400
    
    if 'file' not in status:
        return jsonify({'error': 'Arquivo não encontrado'}), 404
    
    filepath = status['file']
    
    if os.path.exists(filepath):
        return send_file(
            filepath,
            as_attachment=True,
            download_name=os.path.basename(filepath)
        )
    else:
        return jsonify({'error': 'Arquivo não encontrado no servidor'}), 404

@app.route('/api/check-tools')
def check_tools():
    """Verifica se yt-dlp e spotdl estão instalados"""
    tools = {}
    
    # Verifica yt-dlp
    try:
        result = subprocess.run(['yt-dlp', '--version'], capture_output=True, text=True)
        tools['ytdlp'] = {
            'installed': result.returncode == 0,
            'version': result.stdout.strip() if result.returncode == 0 else None
        }
    except:
        tools['ytdlp'] = {'installed': False, 'version': None}
    
    # Verifica spotdl
    try:
        result = subprocess.run(['spotdl', '--version'], capture_output=True, text=True)
        tools['spotdl'] = {
            'installed': result.returncode == 0,
            'version': result.stdout.strip() if result.returncode == 0 else None
        }
    except:
        tools['spotdl'] = {'installed': False, 'version': None}
    
    # Verifica ffmpeg
    try:
        result = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True)
        tools['ffmpeg'] = {
            'installed': result.returncode == 0,
            'version': result.stdout.strip().split('\n')[0] if result.returncode == 0 else None
        }
    except:
        tools['ffmpeg'] = {'installed': False, 'version': None}
    
    return jsonify(tools)

@app.route('/api/clean-downloads', methods=['POST'])
def clean_downloads():
    """Limpa a pasta de downloads"""
    try:
        for file in os.listdir(DOWNLOAD_FOLDER):
            file_path = os.path.join(DOWNLOAD_FOLDER, file)
            if os.path.isfile(file_path):
                os.remove(file_path)
        return jsonify({'message': 'Downloads limpos com sucesso'})
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/test', methods=['GET'])
def test_api():
    """Endpoint de teste"""
    return jsonify({
        'status': 'ok',
        'message': 'API funcionando!',
        'time': datetime.now().isoformat()
    })

if __name__ == '__main__':
    print("="*50)
    print("🎵 Music Downloader - Backend")
    print("Desenvolvido por Michael")
    print("="*50)
    print(f"✅ Servidor rodando em: http://localhost:5000")
    print(f"📁 Pasta de downloads: {os.path.abspath(DOWNLOAD_FOLDER)}")
    print("="*50)
    
    # Verifica ferramentas instaladas
    print("\n🔧 Status das Ferramentas:")
    
    # Verifica yt-dlp
    try:
        result = subprocess.run(['yt-dlp', '--version'], capture_output=True, text=True)
        if result.returncode == 0:
            print(f"  yt-dlp: ✅ Instalado (versão: {result.stdout.strip()})")
        else:
            print(f"  yt-dlp: ❌ Não instalado")
    except:
        print(f"  yt-dlp: ❌ Não instalado")
    
    # Verifica spotdl
    try:
        result = subprocess.run(['spotdl', '--version'], capture_output=True, text=True)
        if result.returncode == 0:
            print(f"  spotdl: ✅ Instalado (versão: {result.stdout.strip()})")
        else:
            print(f"  spotdl: ❌ Não instalado")
    except:
        print(f"  spotdl: ❌ Não instalado")
    
    # Verifica ffmpeg
    try:
        result = subprocess.run(['ffmpeg', '-version'], capture_output=True, text=True)
        if result.returncode == 0:
            version = result.stdout.split('\n')[0]
            print(f"  ffmpeg: ✅ Instalado")
        else:
            print(f"  ffmpeg: ❌ Não instalado")
    except:
        print(f"  ffmpeg: ❌ Não instalado")
    
    print("\n💡 Dica: Use Ctrl+C para parar o servidor")
    print("="*50 + "\n")
    
    app.run(debug=True, port=5000, threaded=True)