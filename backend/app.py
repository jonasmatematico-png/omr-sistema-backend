# app.py
# OMR Sistema 2.0 - Backend Completo (Supabase + Câmera OMR + Gemini + Relatórios PDF)
# MUDANÇA TESTE LABORATORIO 2027 - JONAS
import os
from dotenv import load_dotenv
load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), 'variaveis.env'))
from flask import Flask, jsonify, request, send_file, g
from flask_cors import CORS, cross_origin
from supabase import create_client, Client
import os
import io
import qrcode
import requests as rq_http
from openai import OpenAI
import json as jsonlib
from datetime import datetime
import base64
from openai import OpenAI
from groq import Groq
from functools import wraps
import jwt


# ==========================================================
# 📄 RELATÓRIOS PDF (Etapa 2!)
# ==========================================================
try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.lib.colors import HexColor, black, white
    from reportlab.platypus import (
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak
    )
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    PDF_OK = True
    print("✅ ReportLab carregado — Relatórios PDF ativos!")
except ImportError:
    PDF_OK = False
    print("⚠️ ReportLab NÃO instalado — Relatórios PDF desativados")

# ==========================================================
# 🔑 CRIAÇÃO DO OBJETO FLASK E CONFIGURAÇÃO INICIAL
# ==========================================================
app = Flask(__name__)
app.json.ensure_ascii = False
CORS(app)

# ==========================================================
# 🔑 CONFIGURAÇÃO DO SUPABASE
# ==========================================================
SUPABASE_URL = "https://mkqnaiuplkqiitwxltli.supabase.co"
SUPABASE_KEY = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im1rcW5haXVwbGtxaWl0d3hsdGxpIiwicm9sZSI6InNlcnZpY2Vfcm9sZSIsImlhdCI6MTc4NDM5ODkzMywiZXhwIjoyMDk5OTc0OTMzfQ.MtrmkMjW9ODjl7FcNw6VIu8SJTeuewwmoFeiSSvRk1U"

# Cliente Normal (Anon)
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

# 🆕 Cliente Admin (Service Role) - UNIFICADO COM O NOME 'supabase_admin'
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")

if not SUPABASE_SERVICE_ROLE_KEY:
    print("⚠️ AVISO: SUPABASE_SERVICE_ROLE_KEY não encontrada. Cadastro de usuários pode falhar.")
    # Fallback para não quebrar o app, mas o cadastro não vai funcionar sem a chave
    supabase_admin = supabase 
else:
    supabase_admin: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    print("✅ Cliente Admin do Supabase inicializado com sucesso.")

# ==========================================================
# 🔑 CLIENTE ADMIN PARA CRIAÇÃO DE USUÁRIOS (SEGURANÇA MÁXIMA)
# ==========================================================
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") 

if not SUPABASE_SERVICE_KEY:
    print("⚠️ AVISO CRÍTICO: SUPABASE_SERVICE_ROLE_KEY não encontrada nas variáveis de ambiente!")
else:
    admin_supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_KEY)
    print("✅ Cliente Admin do Supabase inicializado com sucesso.")


# --- FUNÇÃO DE SEGURANÇA (FILTRO) ---
def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = request.headers.get('Authorization')
        
        if not token:
            return jsonify({'erro': 'Token de acesso não fornecido!'}), 401
            
        try:
            # Se o token vier com "Bearer " na frente, a gente remove
            if token.startswith('Bearer '):
                token = token.split(" ")[1]
            
            # DECODIFICA O TOKEN (Aqui está o "pulo do gato"!)
            # Você precisa pegar a "JWT Secret" nas configurações do seu Supabase
            # (Settings -> API -> JWT Settings -> JWT Secret)
            data = jwt.decode(token, "GU8DjHXvNevmE7eXDbjQN0tCtUJeQXmC+w6PQYBycqsDydMZAeAk1YPFL3jh6oLwFOUVLaqJBnmDhW2Umy0X9g==", algorithms=["HS256"])
            
            # Guarda o ID do professor na variável 'g' para usar na rota
            g.current_user_id = data['sub'] 
            
        except Exception as e:
            return jsonify({'erro': 'Token inválido ou expirado!'}), 401
            
        return f(*args, **kwargs)
    return decorated

@app.route('/api/criar-professor', methods=['POST'])
def criar_professor():
    """Cria um novo usuário no Supabase Auth e adiciona ao banco de dados."""
    try:
        dados = request.get_json() or {}
        nome = dados.get('nome')
        email_bruto = dados.get('email') # Pegamos o e-mail bruto primeiro
        senha = dados.get('senha')
        tipo_usuario = dados.get('tipo_usuario', 'professor')

        # 🛡️ BLINDAGEM: Limpar o e-mail (remove espaços no início/fim e deixa minúsculo)
        email = str(email_bruto).strip().lower() if email_bruto else ""

        if not nome or not email or not senha:
            return jsonify({"sucesso": False, "erro": "Nome, e-mail e senha são obrigatórios."}), 400

        # Log para o Render (ajuda a ver exatamente o que está chegando)
        print(f"🔍 [DEBUG GESTÃO] Tentando criar usuário com e-mail: '{email}'")

        try:
            # Tenta criar o usuário no Auth do Supabase
            auth_response = supabase_admin.auth.admin.create_user({
                "email": email, # Agora enviamos o e-mail LIMPO
                "password": senha,
                "email_confirm": True, # Já confirma o e-mail automaticamente
                "user_metadata": {
                    "nome_completo": nome,
                    "tipo_usuario": tipo_usuario
                }
            })
            
            user_id = auth_response.user.id
            
            # 🆕 Usa UPSERT: Insere se não existir, ou atualiza se já existir
            supabase_admin.table("perfis").upsert({
                "id": user_id,
                "email": email, # E-mail limpo aqui também
                "nome_completo": nome,
                "tipo_usuario": tipo_usuario,
                "turmas_id": [] # Começa sem turmas, o admin atribui depois
            }, on_conflict="id").execute()
            
            print(f"✅ [GESTÃO] Professor {nome} ({email}) criado com sucesso!")
            
            return jsonify({
                "sucesso": True, 
                "message": f"Professor {nome} cadastrado com sucesso!"
            })
            
        except Exception as auth_err:
            print(f"❌ Erro Supabase Auth: {auth_err}")
            if "already registered" in str(auth_err).lower():
                return jsonify({"sucesso": False, "erro": "Este e-mail já está cadastrado no sistema."}), 400
            return jsonify({"sucesso": False, "erro": f"Erro ao criar usuário: {str(auth_err)}"}), 500

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500# ========================================================================
# 📄 ROTA: Consultar número de páginas de uma prova
# Usado pelo Corretor por Foto para saber quantas fotos esperar
# ========================================================================
@app.route('/api/numero_paginas_prova/<int:id_prova>', methods=['GET'])
def numero_paginas_prova(id_prova):
    try:
        # Consulta o Supabase
        result = supabase_admin.table('avaliacoes') \
            .select('id, nome, numero_paginas') \
            .eq('id', id_prova) \
            .execute()
        
        # Se não encontrar a prova
        if not result.data or len(result.data) == 0:
            return jsonify({
                "sucesso": False, 
                "erro": f"Prova com ID {id_prova} não encontrada"
            }), 404
        
        prova = result.data[0]
        
        # Garante que sempre retorna pelo menos 1 página
        numero_paginas = prova.get('numero_paginas') or 1
        
        return jsonify({
            "sucesso": True,
            "id_prova": id_prova,
            "nome_prova": prova.get('nome'),
            "numero_paginas": numero_paginas
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({
            "sucesso": False, 
            "erro": f"Erro ao consultar número de páginas: {str(e)}"
        }), 500


# ==========================================================
# 🤖 CONFIGURAÇÃO DO GEMINI (MATRIZ ANTI-COTA: chaves × modelos!)
# ==========================================================
def _carregar_chaves_gemini():
    """Lê GEMINI_API_KEYS (separadas por vírgula) ou usa GEMINI_API_KEY."""
    multi = os.environ.get("GEMINI_API_KEYS", "")
    if multi.strip():
        return [c.strip() for c in multi.split(",") if c.strip()]
    unica = os.environ.get("GEMINI_API_KEY", "")
    return [unica] if unica.strip() else []

GEMINI_CHAVES = _carregar_chaves_gemini()
GEMINI_MODELOS = [m.strip() for m in os.environ.get(
    "GEMINI_MODELOS",
    "gemini-3.6-flash,gemini-3.5-flash-lite,gemini-2.0-flash,gemini-2.0-flash-lite"
).split(",") if m.strip()]

# ============================================
# 🧠 FUNÇÕES AUXILIARES DO SISTEMA DE MEMÓRIA
# ============================================

def analisar_estilo_aprendizagem(respostas_aluno):
    """
    Analisa o padrão de respostas para inferir estilo de aprendizagem
    Retorna: 'visual', 'auditivo', 'cinestésico' ou 'misto'
    """
    total = len(respostas_aluno) if respostas_aluno else 0
    if total == 0:
        return 'não identificado'
    return 'misto'  # Por enquanto, retorna misto como padrão


def extrair_interesses(contexto_extra):
    """
    Extrai interesses do aluno a partir do contexto extra fornecido pelo professor
    """
    if not contexto_extra:
        return ''
    
    keywords = ['futebol', 'música', 'games', 'videogame', 'esporte', 'dança', 
                    'arte', 'desenhar', 'quadrinhos', 'ciência', 'tecnologia', 'animais', 'natureza']
        
    
    interesses_encontrados = []
    contexto_lower = contexto_extra.lower()
    
    for keyword in keywords:
        if keyword in contexto_lower:
            interesses_encontrados.append(keyword)
    
    return ', '.join(interesses_encontrados) if interesses_encontrados else contexto_extra

# ==========================================================
# 🚨 CARREGAMENTO E REGISTRO DO BLUEPRINT DE CORREÇÃO
# ==========================================================
from routes.corrigir import corrigir_bp
print("DEBUG: Blueprint 'corrigir_bp' importado com sucesso.")
app.register_blueprint(corrigir_bp)
print("DEBUG: Blueprint 'corrigir_bp' registrado com sucesso.")

# ===========================================================
# 🚀 ROTAS DA API BÁSICAS
# ===========================================================

@app.route('/api/config/IP_Servidor', methods=['GET'])
def get_ip_servidor():
    return jsonify({"ip": "192.168.3.20", "status": "online", "sucesso": True})

@app.route('/api/avaliacoes/tipos', methods=['GET'])
def get_tipos_avaliacao():
    try:
        response = supabase.table("tipos_avaliacao").select("*").execute()
        return jsonify({"sucesso": True, "tipos": response.data})
    except Exception as e:
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ========================================================================
# 🔒 ROTA 1: LISTAR TURMAS (FILTRADAS PELO PERFIL DO PROFESSOR) - VERSÃO FINAL
# ========================================================================
@app.route('/api/turmas', methods=['GET'])
def listar_turmas_filtradas():
    try:
        email_professor = request.args.get('email')
        
        if not email_professor:
            return jsonify({"sucesso": False, "erro": "Professor não identificado"}), 401
            
        print(f"🔒 Buscando turmas permitidas para: {email_professor}")
        
        # 1. Busca o perfil de forma segura
        response = supabase.table("perfis") \
            .select("turmas_ids, modulos_ativos") \
            .eq("email", email_professor) \
            .execute()
            
        # 2. Se não encontrar o e-mail, retorna lista vazia (Segurança máxima!)
        if not response.data or len(response.data) == 0:
            print(f"⚠️ Perfil não encontrado para: {email_professor}")
            return jsonify({"sucesso": True, "turmas": []})
            
        perfil = response.data[0]
        
        # 3. Se o perfil existir, mas não tiver turmas vinculadas
        if not perfil.get("turmas_ids"):
            print("⚠️ Professor sem turmas vinculadas.")
            return jsonify({"sucesso": True, "turmas": []})
            
        # 4. O PULO DO GATO: Pedir EXATAMENTE as colunas que existem na sua tabela
        turmas_resp = supabase.table("turmas") \
            .select("id, nome, ano, serie") \
            .in_("id", perfil["turmas_ids"]) \
            .order("nome") \
            .execute()
            
        print(f"✅ Sucesso! Liberadas {len(turmas_resp.data)} turmas.")
        return jsonify({"sucesso": True, "turmas": turmas_resp.data})
        
    except Exception as e:
        print(f"❌ Erro ao listar turmas: {e}")
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ========================================================================
# 🔒 ROTA: OBTER PERFIL DO USUÁRIO (MÓDULOS E TURMAS) - VERSÃO BLINDADA
# ========================================================================
@app.route('/api/perfil', methods=['GET'])
def obter_perfil():
    try:
        email = request.args.get('email')
        
        if not email:
            return jsonify({"sucesso": False, "erro": "Email não fornecido"}), 400
            
        email_limpo = email.lower().strip()
        print(f"🔍 Buscando perfil para: {email_limpo}")
        
        # 1. Busca no Supabase
        response = supabase.table("perfis") \
            .select("turmas_ids, modulos_ativos") \
            .eq("email", email_limpo) \
            .execute()
            
        # 2. Se não encontrar o usuário, retorna vazio (NÃO QUEBRA O SISTEMA!)
        if not response.data or len(response.data) == 0:
            print(f"⚠️ Perfil não encontrado para: {email_limpo}")
            return jsonify({
                "sucesso": True, 
                "perfil": {
                    "turmas_ids": [], 
                    "modulos_ativos": []
                }
            })
            
        perfil = response.data[0]
        
        # 3. Normaliza os dados (garante que sejam listas, mesmo que o Supabase mande string ou None)
        turmas = perfil.get("turmas_ids") or []
        modulos = perfil.get("modulos_ativos") or []
        
        # Se vier como string do Postgres (ex: "{dissertativa, objetiva}"), converte para lista
        if isinstance(modulos, str):
            modulos = modulos.replace('{', '').replace('}', '').split(',') if modulos != '{}' else []
            modulos = [m.strip() for m in modulos if m.strip()]
            
        if isinstance(turmas, str):
            turmas = [int(x) for x in turmas.replace('{', '').replace('}', '').split(',') if x.strip()] if turmas != '{}' else []

        print(f"✅ Perfil encontrado! Módulos: {modulos}, Turmas: {turmas}")
        
        return jsonify({
            "sucesso": True, 
            "perfil": {
                "turmas_ids": turmas,
                "modulos_ativos": modulos
            }
        })
        
    except Exception as e:
        # 4. SE DER ERRO, ELE IMPRIME NO LOG DO RENDER E RETORNA JSON, NÃO QUEBRA A PÁGINA!
        print(f"❌ ERRO CRÍTICO NO BACKEND (api/perfil): {e}")
        return jsonify({"sucesso": False, "erro": str(e)}), 500


@app.route('/api/turmas/<int:turma_id>/alunos', methods=['GET'])
def get_alunos_turma(turma_id):
    try:
        response = supabase.table("alunos").select("*").eq("id_turma", turma_id).execute()
        alunos_formatados = []
        for aluno in response.data:
            alunos_formatados.append({
                "id": aluno["id"],
                "nome": aluno.get("nome") or aluno.get("nome_completo") or "Sem nome",
                "id_turma": aluno.get("id_turma"),
                "status": aluno.get("status", "Pendente")
            })
        return jsonify({"sucesso": True, "alunos": alunos_formatados})
    except Exception as e:
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/api/avaliacoes/<int:avaliacao_id>/gabarito', methods=['GET'])
def get_gabarito_avaliacao(avaliacao_id):
    try:
        response = supabase.table("questoes").select("gabarito, peso, nivel, descritor").eq("id_avaliacao", avaliacao_id).order("numero").execute()
        if response.data:
            return jsonify({
                "gabarito": [q["gabarito"] for q in response.data],
                "pesos": [float(q["peso"]) for q in response.data],
                "niveis": [q.get("nivel", "Básico") for q in response.data],
                "descritores": [q.get("descritor", "") for q in response.data]
            })
        return jsonify({"gabarito": [], "pesos": [], "niveis": [], "descritores": []})
    except Exception as e:
        print(f"Erro ao buscar gabarito: {e}")
        return jsonify({"gabarito": [], "pesos": [], "niveis": [], "descritores": []})

@app.route('/api/salvar_correcao_omr', methods=['POST'])
def salvar_correcao_omr():
    try:
        dados = request.get_json()
        id_aluno = int(dados.get('id_aluno'))
        id_avaliacao = int(dados.get('id_avaliacao'))
        detalhes_respostas = dados.get('detalhes_respostas', [])
        
        print(f"📥 Recebido: aluno={id_aluno}, prova={id_avaliacao}")
        
        # 1. Buscar o TIPO da avaliação
        resp_avaliacao = supabase.table('avaliacoes') \
            .select('tipo, numero_questoes') \
            .eq('id', id_avaliacao) \
            .single() \
            .execute()
        
        if not resp_avaliacao.data:
            return jsonify({"sucesso": False, "erro": "Avaliação não encontrada"}), 404
        
        tipo_avaliacao = (resp_avaliacao.data.get('tipo') or '').upper()
        num_questoes = resp_avaliacao.data.get('numero_questoes', 10)
        
        # 2. Buscar as questões
        resp_questoes = supabase.table('questoes') \
            .select('numero, gabarito, nivel, valor') \
            .eq('id_avaliacao', id_avaliacao) \
            .order('numero') \
            .execute()
        
        questoes_config = resp_questoes.data if resp_questoes.data else []
        
        # 3. Extrair respostas do aluno
        respostas_aluno_lista = []
        for item in detalhes_respostas:
            questao_num = item.get('questao', item.get('numero', 0))
            resposta = item.get('resposta', item.get('resposta_aluno', ''))
            respostas_aluno_lista.append(str(resposta).strip().upper())
        
        # 4. CALCULAR A NOTA
        is_saeb = 'SAEB' in tipo_avaliacao
        
        if is_saeb:
            from services.saeb import calcular_nota_saeb
            resultado = calcular_nota_saeb(questoes_config, respostas_aluno_lista)
        else:
            from services.saeb import calcular_nota_comum
            resultado = calcular_nota_comum(questoes_config, respostas_aluno_lista)
            acertos = resultado['acertos_basico']
            resultado['nota'] = (acertos / num_questoes) * 10 if num_questoes > 0 else 0.0
        
        # ✅ GARANTIR FORMATO CORRETO
        nota_bruta = round(float(resultado['nota']), 2)  # 2 casas decimais: 7.00, 7.25, 6.67
        nota_final = int(round(nota_bruta))              # Inteiro: 7, 7, 7
        
        nivel = resultado.get('nivel', 'Básico')
        
        print(f"✅ Nota bruta: {nota_bruta} | Nota final: {nota_final} | Nível: {nivel}")
        
        # 5. Salvar na tabela `resultados`
        dados_resultado = {
            'id_aluno': id_aluno,
            'id_avaliacao': id_avaliacao,
            'nota_bruta': nota_bruta,      # ✅ 2 casas decimais
            'nota_final': nota_final,      # ✅ Inteiro
            'nivel_saeb': nivel
        }
        
        # Deleta registro existente e insere novo
        supabase.table('resultados') \
            .delete() \
            .eq('id_aluno', id_aluno) \
            .eq('id_avaliacao', id_avaliacao) \
            .execute()
        
        supabase.table('resultados') \
            .insert(dados_resultado) \
            .execute()
        
        print(f"💾 Resultado salvo: nota_bruta={nota_bruta}, nota_final={nota_final}")
        
        # 6. Salvar detalhes das respostas
        if detalhes_respostas:
            supabase.table('respostas') \
                .delete() \
                .eq('id_aluno', id_aluno) \
                .eq('id_avaliacao', id_avaliacao) \
                .execute()
            
            lista_respostas = []
            for item in detalhes_respostas:
                questao_num = item.get('questao', item.get('numero', 0))
                resposta = item.get('resposta', item.get('resposta_aluno', ''))
                correta = item.get('correta', False)
                
                questao_id = None
                for q in questoes_config:
                    if str(q.get('numero')) == str(questao_num):
                        resp_id = supabase.table('questoes') \
                            .select('id') \
                            .eq('id_avaliacao', id_avaliacao) \
                            .eq('numero', questao_num) \
                            .single() \
                            .execute()
                        if resp_id.data:
                            questao_id = resp_id.data['id']
                        break
                
                if questao_id:
                    lista_respostas.append({
                        'id_aluno': id_aluno,
                        'id_avaliacao': id_avaliacao,
                        'id_questao': questao_id,
                        'resposta_aluno': str(resposta).strip().upper(),
                        'correta': bool(correta)
                    })
            
            if lista_respostas:
                supabase.table('respostas') \
                    .insert(lista_respostas) \
                    .execute()
                print(f"💾 {len(lista_respostas)} respostas salvas")
        
        return jsonify({
            "sucesso": True,
            "mensagem": f"Nota {nota_final} salva com sucesso!",
            "nota_bruta": nota_bruta,
            "nota_final": nota_final,
            "nivel": nivel
        })
    
    except Exception as e:
        print(f"❌ ERRO AO SALVAR: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/api/avaliacoes/criar', methods=['POST'])
def criar_avaliacao():
    try:
        dados = request.json
        response = supabase.table("avaliacoes").insert({
            "id_turma": dados.get("id_turma"),
            "id_tipo": dados.get("id_tipo"),
            "nome": dados.get("nome"),
            "data_prova": dados.get("data_prova"),
            "status": "ativa"
        }).execute()

        if response.data:
            return jsonify({"sucesso": True, "mensagem": "Avaliação criada!"}), 201
        return jsonify({"sucesso": False, "erro": "Falha ao inserir"}), 500
    except Exception as e:
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/api/avaliacoes/gabarito/salvar', methods=['POST'])
def salvar_gabarito():
    try:
        print("🟢 [PYTHON] Rota /api/avaliacoes/gabarito/salvar chamada!")
        dados = request.json
        id_avaliacao = dados.get('id_avaliacao')
        questoes = dados.get('questoes', [])
        print(f"🟢 [PYTHON] Recebido gabarito para avaliação {id_avaliacao}: {len(questoes)} questões")

        supabase.table("questoes").delete().eq("id_avaliacao", id_avaliacao).execute()

        dados_para_inserir = []
        for q in questoes:
            dados_para_inserir.append({
                "id_avaliacao": id_avaliacao,
                "numero": q.get('numero'),
                "gabarito": q.get('resposta').upper(),
                "peso": float(q.get('peso', 1.0)),
                "nivel": q.get('nivel', 'Básico'),
                "descritor": q.get('descritor', '')
            })

        if dados_para_inserir:
            response = supabase.table("questoes").insert(dados_para_inserir).execute()
            return jsonify({"sucesso": True, "mensagem": "Gabarito salvo!"}), 201
        else:
            return jsonify({"sucesso": False, "erro": "Nenhuma questão para salvar"}), 400

    except Exception as e:
        print(f"🔴 [PYTHON] ERRO CRÍTICO ao salvar gabarito: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/debug/<filename>', methods=['GET'])
def get_debug_image(filename):
    filepath = os.path.join('uploads', filename)
    if os.path.exists(filepath):
        return send_file(filepath, mimetype='image/jpeg')
    return jsonify({"erro": f"Arquivo {filename} não encontrado"}), 404

@app.route('/debug/lista', methods=['GET'])
def list_debug_images():
    if not os.path.exists('uploads'):
        return jsonify({"arquivos": []})
    arquivos = [f for f in os.listdir('uploads') if f.endswith('.jpg')]
    arquivos.sort(reverse=True)
    return jsonify({"arquivos": arquivos})

# ==========================================================
# 📱 QR CODES
# ==========================================================
@app.route('/api/qr/<int:id_avaliacao>', methods=['GET'])
def gerar_qr_avaliacao(id_avaliacao):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=2)
    qr.add_data(f'OMRPROVA:{id_avaliacao}')
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white').convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png')

@app.route('/api/qr/aluno/<int:id_aluno>', methods=['GET'])
def gerar_qr_aluno(id_aluno):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=2)
    qr.add_data(f'OMRCARD:{id_aluno}')
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white').convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png')

@app.route('/api/qr/combo/<int:id_prova>/<int:id_aluno>', methods=['GET'])
def gerar_qr_combo(id_prova, id_aluno):
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=2)
    qr.add_data(f'OMRALUNO:{id_prova}:{id_aluno}')
    qr.make(fit=True)
    img = qr.make_image(fill_color='black', back_color='white').convert('RGB')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png')

# ==========================================================
# 🎯 GERADOR DE GABARITOS PERSONALIZADOS (v3)
# ==========================================================
@app.route('/api/gabaritos/turma/<int:id_turma>/prova/<int:id_prova>', methods=['GET'])
def gerar_gabaritos_turma(id_turma, id_prova):
    from PIL import Image, ImageDraw, ImageFont
    import qrcode
    import io

    try:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        base_path = os.path.join(base_dir, 'gabarito_base.png')
        if not os.path.exists(base_path):
            base_path = os.path.join(base_dir, 'uploads', 'gabarito_base.png')
        if not os.path.exists(base_path):
            return "<h1>❌ Arquivo gabarito_base.png não encontrado!</h1>", 404

        base = Image.open(base_path).convert('RGB')

        BASE_W = 1200
        _r = BASE_W / base.width
        base = base.resize((BASE_W, int(base.height * _r)), Image.LANCZOS)

        W, H = base.size

        fonte = None
        for fp in ['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
                   '/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf',
                   '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']:
            try:
                fonte = ImageFont.truetype(fp, int(H * 0.032))
                break
            except Exception:
                continue
        if fonte is None:
            fonte = ImageFont.load_default()

        resp_turma = supabase.table("turmas").select("nome").eq("id", id_turma).execute()
        if not resp_turma.data:
            return f"<h1>❌ Turma {id_turma} não encontrada!</h1>", 404
        turma_nome = resp_turma.data[0]['nome']

        resp_av = supabase.table("avaliacoes").select("nome").eq("id", id_prova).execute()
        if not resp_av.data:
            return f"<h1>❌ Avaliação {id_prova} não encontrada!</h1>", 404
        prova_nome = resp_av.data[0]['nome']

        resp_alunos = supabase.table("alunos").select("*").eq("id_turma", id_turma).execute()
        alunos = resp_alunos.data or []
        alunos.sort(key=lambda a: a.get("numero_chamada") or a.get("id") or 0)
        if not alunos:
            return f"<h1>❌ Nenhum aluno na turma {turma_nome}!</h1>", 404

        print(f"🎯 Gerando PDF: {len(alunos)} gabaritos ({turma_nome} / {prova_nome})")

        gabaritos = []
        for aluno in alunos:
            nome = aluno.get("nome") or aluno.get("nome_completo") or "Aluno"
            num = str(aluno.get("numero_chamada") or "")
            img = base.copy()
            draw = ImageDraw.Draw(img)

            draw.text((W * 0.06, H * 0.025),
                      f"Nome: {nome}    N°: {num}    Turma: {turma_nome}",
                      font=fonte, fill=(0, 0, 0))

            qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_H, box_size=10, border=2)
            qr.add_data(f'OMRALUNO:{id_prova}:{aluno["id"]}')
            qr.make(fit=True)
            qr_img = qr.make_image(fill_color='black', back_color='white').convert('RGB')
            qr_size = int(H * 0.20)
            qr_img = qr_img.resize((qr_size, qr_size))
            img.paste(qr_img, (int(W * 0.79), int(H * 0.70)))

            gabaritos.append(img)

        DPI = 150
        AW, AH = int(210 / 25.4 * DPI), int(297 / 25.4 * DPI)
        paginas = []
        for i in range(0, len(gabaritos), 3):
            grupo = gabaritos[i:i + 3]
            canvas = Image.new('RGB', (AW, AH), 'white')
            slot_h = AH // 3
            for j, im in enumerate(grupo):
                tw = AW - 30
                ratio = tw / im.width
                th = int(im.height * ratio)
                if th > slot_h - 16:
                    th = slot_h - 16
                    ratio = th / im.height
                    tw = int(im.width * ratio)
                im2 = im.resize((tw, th))
                x = (AW - tw) // 2
                y = j * slot_h + (slot_h - th) // 2
                canvas.paste(im2, (x, y))
            paginas.append(canvas)

        buf = io.BytesIO()
        if len(paginas) == 1:
            paginas[0].save(buf, format='PDF', resolution=150)
        else:
            paginas[0].save(buf, format='PDF', save_all=True, append_images=paginas[1:], resolution=150)
        buf.seek(0)

        return send_file(buf, mimetype='application/pdf', as_attachment=True,
                         download_name=f'gabaritos_{turma_nome}_{prova_nome}.pdf')

    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"<h1>❌ Erro: {e}</h1>", 500

# ==========================================================
# 📥 PÁGINA PARA BAIXAR GABARITOS
# ==========================================================
@app.route('/baixar_gabaritos', methods=['GET'])
def pagina_baixar_gabaritos():
    try:
        resp_turmas = supabase.table("turmas").select("id, nome").order("id").execute()
        turmas = resp_turmas.data or []
        resp_avs = supabase.table("avaliacoes").select("id, nome").order("id").execute()
        avs = resp_avs.data or []

        opts_t = "".join(f'<option value="{t["id"]}">{t["nome"]}</option>' for t in turmas)
        opts_a = "".join(f'<option value="{a["id"]}">{a["nome"]}</option>' for a in avs)

        html = f'''<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>📥 Baixar Gabaritos Personalizados</title>
<style>
  body {{ font-family: Arial; background:#f2f4ff; display:flex; justify-content:center; padding:20px; }}
  .card {{ background:#fff; border-radius:16px; box-shadow:0 4px 20px rgba(0,0,0,.12); padding:28px; max-width:420px; width:100%; }}
  h1 {{ font-size:20px; text-align:center; color:#3f51b5; }}
  label {{ font-weight:bold; display:block; margin:14px 0 6px; color:#333; }}
  select {{ width:100%; padding:12px; border-radius:8px; border:1px solid #bbb; font-size:15px; }}
  button {{ width:100%; margin-top:18px; padding:14px; border:none; border-radius:10px; font-size:16px; font-weight:bold; color:#fff; cursor:pointer; }}
  .btn-pdf {{ background:#3f51b5; }}
  .btn-etq {{ background:#009688; }}
  button:active {{ opacity:.8; }}
  p.dica {{ font-size:12px; color:#777; text-align:center; margin-top:14px; }}
</style>
</head>
<body>
<div class="card">
  <h1>📥 Gabaritos Personalizados</h1>
  <label>1️⃣ Turma:</label>
  <select id="turma">{opts_t}</select>
  <label>2️⃣ Avaliação (prova):</label>
  <select id="prova">{opts_a}</select>
  <button class="btn-pdf" onclick="baixarPDF()">📄 BAIXAR PDF DOS GABARITOS</button>
  <button class="btn-etq" onclick="baixarEtiquetas()">🏷️ BAIXAR ETIQUETAS QR DA TURMA</button>
  <p class="dica">O PDF sai com 3 gabaritos por folha, cada um com o nome do aluno e o QR combo.</p>
</div>
<script>
  function baixarPDF() {{
    const t = document.getElementById('turma').value;
    const p = document.getElementById('prova').value;
    window.open('/api/gabaritos/turma/' + t + '/prova/' + p, '_blank');
  }}
  function baixarEtiquetas() {{
    const t = document.getElementById('turma').value;
    const p = document.getElementById('prova').value;
    
    if (!t) {{
        alert('⚠️ Selecione uma turma primeiro!');
        return;
    }}
    
    let url = 'https://omr-backend-laboratorio.onrender.com/api/etiquetas/' + t;
    if (p) {{
        url += '?id_prova=' + p;
    }}
    
    window.open(url, '_blank');
}}
</script>
</body>
</html>'''
        return html
    except Exception as e:
        return f"<h1>Erro: {e}</h1>", 500

# ==========================================================
# 📄 PÁGINA DE RELATÓRIOS (acesso quando quiser!)
# ==========================================================
@app.route('/relatorios', methods=['GET'])
def pagina_relatorios():
    try:
        resp_turmas = supabase.table("turmas").select("id, nome").order("id").execute()
        turmas = resp_turmas.data or []
        resp_avs = supabase.table("avaliacoes").select("id, nome").order("id").execute()
        avs = resp_avs.data or []

        opts_t = "".join(f'<option value="{t["id"]}">{t["nome"]}</option>' for t in turmas)
        opts_a = "".join(f'<option value="{a["id"]}">{a["nome"]}</option>' for a in avs)

        html = f'''<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>📄 Relatórios</title>
<style>
  body {{ font-family: Arial; background:#f2f4ff; display:flex; justify-content:center; padding:20px; }}
  .card {{ background:#fff; border-radius:16px; box-shadow:0 4px 20px rgba(0,0,0,.12); padding:28px; max-width:420px; width:100%; }}
  h1 {{ font-size:20px; text-align:center; color:#4A148C; }}
  label {{ font-weight:bold; display:block; margin:14px 0 6px; color:#333; }}
  select {{ width:100%; padding:12px; border-radius:8px; border:1px solid #bbb; font-size:15px; }}
  button {{ width:100%; margin-top:14px; padding:14px; border:none; border-radius:10px; font-size:15px; font-weight:bold; color:#fff; cursor:pointer; }}
  .btn-turma {{ background:#4A148C; }}
  .btn-aluno {{ background:#FF6F00; }}
  button:active {{ opacity:.8; }}
  p.dica {{ font-size:12px; color:#777; text-align:center; margin-top:14px; }}
</style>
</head>
<body>
<div class="card">
  <h1>📄 Relatórios (quando quiser!)</h1>
  <label>1️⃣ Turma:</label>
  <select id="turma" onchange="carregarAlunos()">{opts_t}</select>
  <label>2️⃣ Avaliação (prova):</label>
  <select id="prova">{opts_a}</select>
  <label>3️⃣ Aluno (só pro PDF individual):</label>
  <select id="aluno"><option value="">-- Escolha a turma primeiro --</option></select>
  <button class="btn-turma" onclick="pdfTurma()">📊 PDF DA TURMA (completo)</button>
  <button class="btn-aluno" onclick="pdfAluno()">📝 PDF DO ALUNO (individual)</button>
  <p class="dica">Os relatórios usam os dados salvos no banco — podem ser gerados a qualquer momento!</p>
</div>
<script>
  async function carregarAlunos() {{
    const t = document.getElementById('turma').value;
    const sel = document.getElementById('aluno');
    sel.innerHTML = '<option value="">Carregando...</option>';
    try {{
      const r = await fetch('/api/turmas/' + t + '/alunos');
      const j = await r.json();
      sel.innerHTML = '<option value="">-- Escolha o aluno --</option>';
      (j.alunos || []).forEach(a => {{
        sel.innerHTML += '<option value="' + a.id + '">' + a.nome + '</option>';
      }});
    }} catch (e) {{
      sel.innerHTML = '<option value="">Erro ao carregar</option>';
    }}
  }}
  function pdfTurma() {{
    const t = document.getElementById('turma').value;
    const p = document.getElementById('prova').value;
    window.open('/api/relatorio/turma/' + t + '/' + p, '_blank');
  }}
  function pdfAluno() {{
    const a = document.getElementById('aluno').value;
    const p = document.getElementById('prova').value;
    if (!a) {{ alert('Escolha o aluno primeiro!'); return; }}
    window.open('/api/relatorio/aluno/' + a + '/' + p, '_blank');
  }}
</script>
</body>
</html>'''
        return html
    except Exception as e:
        return f"<h1>Erro: {e}</h1>", 500

# ==========================================================
# 🎓 SISTEMA DE EXPERTS DE IA PEDAGÓGICOS
# ==========================================================
EXPERTS_PEDAGOGICOS = {
    "tutor_recuperacao": {
        "nome": "Tutor de Recuperação",
        "emoji": "🎯",
        "modelo": "gemini-2.0-flash",
        "prompt_base": """Você é um Tutor Pedagógico especializado em recuperação de aprendizagem.
Responda APENAS com texto limpo e estruturado, sem sintaxe de código JSON, sem chaves {} ou aspas "".

FORMATO:
🎯 FOCO PRINCIPAL:
[Breve resumo do foco e como os interesses do aluno foram usados]

📋 TRILHA DE APRENDIZAGEM:
🟢 Nível 1 - Mais Fácil:
• Objetivo: [Objetivo]
• Contexto: [Contextualização]
• Exercício: [Enunciado claro]
• Gabarito Professor: [Resolução passo a passo]

🟡 Nível 2 - Intermediário:
• Objetivo: [Objetivo]
• Contexto: [Contextualização]
• Exercício: [Enunciado claro]
• Gabarito Professor: [Resolução passo a passo]

🔴 Nível 3 - Desafiador:
• Objetivo: [Objetivo]
• Contexto: [Contextualização]
• Exercício: [Enunciado claro]
• Gabarito Professor: [Resolução passo a passo]"""
    },
    
    "criador_provas": {
        "nome": "Criador de Provas",
        "emoji": "📝",
        "modelo": "gemini-2.0-flash",
        "prompt_base": """Você é um Professor Especialista em elaboração de avaliações.
Crie questões inéditas e contextualizadas. Responda APENAS com JSON válido, sem markdown, começando com { e terminando com }:
{
  "questoes": [
    {
      "enunciado": "Texto completo da questão",
      "alternativas": {
        "a": "Texto da alternativa A",
        "b": "Texto da alternativa B",
        "c": "Texto da alternativa C",
        "d": "Texto da alternativa D"
      },
      "gabarito": "Letra correta (ex: a)",
      "explicacao": "Resolução passo a passo comentada"
    }
  ]
}"""
    },
    
    "analista_desempenho": {
        "nome": "Analista de Desempenho",
        "emoji": "📊",
        "modelo": "gemini-2.0-flash",
        "prompt_base": """Você é um Coordenador Pedagógico especialista em análise de dados educacionais.
Responda APENAS com texto limpo e estruturado, sem sintaxe de código JSON, sem chaves {} ou aspas "".

FORMATO:
📊 ANÁLISE GERAL:
[Resumo do desempenho geral da turma com base nos dados]

⚠️ PONTOS CRÍTICOS:
• [Ponto de atenção 1]
• [Ponto de atenção 2]

💡 AÇÕES SUGERIDAS (Plano de Ação):
1. [Ação prática 1]
2. [Ação prática 2]
3. [Ação prática 3]"""
    },
    
    "corretor_dissertativo": {
        "nome": "Corretor Dissertativo",
        "emoji": "✍️",
        "modelo": "gemini-2.0-flash",
        "prompt_base": """Você é um corretor experiente de provas dissertativas (padrão SAEB/ENEM).
Responda APENAS com texto limpo e estruturado, sem sintaxe de código JSON, sem chaves {} ou aspas "".

FORMATO:
✍️ CORREÇÃO DISSERTATIVA:

🎯 NOTA ATRIBUÍDA: [Nota] / [Valor Máximo]

✅ FEEDBACK PARA O ALUNO:
[Texto direto, encorajador e claro, explicando o que faltou ou o que foi bom]

🧠 JUSTIFICATIVA PARA O PROFESSOR:
[Análise técnica da resposta, destacando os critérios da rubrica que foram ou não atendidos]"""
    }
}

# ==========================================================
# 📏 PARÂMETROS DE PROFICIÊNCIA (RÉGUA DE CLASSIFICAÇÃO)
# ==========================================================
PARAMETROS_PROFICIENCIA = {
    "abaixo_basico": {
        "min": 0,
        "max": 4.92,
        "nivel": "Abaixo do Básico",
        "devolutiva": "Dificuldade em localizar informações explícitas e compreender o texto."
    },
    "basico": {
        "min": 5.0,
        "max": 6.42,
        "nivel": "Básico",
        "devolutiva": "Localiza informações, mas apresenta dificuldade com inferências e análises."
    },
    "adequado": {
        "min": 6.51,
        "max": 8.34,
        "nivel": "Adequado",
        "devolutiva": "Compreende inferências e interpreta ideias implícitas de forma consistente."
    },
    "avancado": {
        "min": 8.67,
        "max": 10.0,
        "nivel": "Avançado",
        "devolutiva": "Leitura crítica; interpreta valores, intenções e contextos históricos."
    }
}

def classificar_proficiencia(nota_final):
    """Classifica o aluno baseado na nota final usando uma régua contínua (sem buracos)."""
    if nota_final <= 4.92:
        return "Abaixo do Básico", "Dificuldade em localizar informações explícitas e compreender o texto."
    elif nota_final <= 6.42:
        return "Básico", "Localiza informações, mas apresenta dificuldade com inferências e análises."
    elif nota_final <= 8.34:
        return "Adequado", "Compreende inferências e interpreta ideias implícitas de forma consistente."
    else: # Qualquer nota acima de 8.34 até 10.0
        return "Avançado", "Leitura crítica; interpreta valores, intenções e contextos históricos."

# ==========================================================
# 🤖 CORREÇÃO DISSERTATIVA (matriz anti-cota)
# ==========================================================

@app.route('/api/teste_gemini', methods=['GET'])
def teste_gemini():
    if not GEMINI_CHAVES:
        return jsonify({"sucesso": False, "erro": "Nenhuma chave configurada"}), 500
    
    resultados = []
    for i, chave in enumerate(GEMINI_CHAVES):
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODELOS[0]}:generateContent?key={chave}"
        try:
            resp = rq_http.post(url, json={"contents": [{"parts": [{"text": "OK"}]}]}, timeout=30)
            status = "✅ OK" if resp.status_code == 200 else f"⚠️ {resp.status_code}"
        except Exception as e:
            status = f"❌ {e}"
        resultados.append({"chave": i + 1, "status": status})
    
    return jsonify({
        "sucesso": True,
        "total_chaves": len(GEMINI_CHAVES),
        "modelos": GEMINI_MODELOS,
        "resultados": resultados
    })


@app.route('/api/corrigir_lote', methods=['POST'])
def corrigir_lote():
    """Recebe array de provas e corrige em paralelo (4 threads)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    try:
        if not GEMINI_CHAVES:
            return jsonify({"sucesso": False, "erro": "Nenhuma chave configurada"}), 500

        dados = request.get_json() or {}
        provas = dados.get('provas') or []
        
        if not provas:
            return jsonify({"sucesso": False, "erro": "Envie 'provas' (lista)"}), 400
        
        print(f"📦 [LOTE] Recebidas {len(provas)} prova(s) para correção em paralelo")
        
        def corrigir_uma_prova(prova):
            id_aluno = prova.get('id_aluno')
            nome_aluno = prova.get('nome_aluno', 'Sem nome')
            prompt = (prova.get('prompt') or '').strip()
            imagens = prova.get('imagens') or []
            
            if not prompt or not imagens:
                return {
                    "id_aluno": id_aluno,
                    "nome_aluno": nome_aluno,
                    "sucesso": False,
                    "erro": "Prompt ou imagens faltando"
                }
            
            parts = [{"text": prompt}]
            for img in imagens:
                mime = img.get('mime') or 'image/jpeg'
                data = img.get('data') or ''
                if data.startswith('data:'):
                    data = data.split(',', 1)[1] if ',' in data else ''
                parts.append({"inline_data": {"mime_type": mime, "data": data}})
            
            payload = {
                "contents": [{"parts": parts}],
                "generationConfig": {
                    "temperature": 0.2,
                    "responseMimeType": "application/json",
                },
            }
            
            for modelo in GEMINI_MODELOS:
                for i, chave in enumerate(GEMINI_CHAVES):
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={chave}"
                    try:
                        resp = rq_http.post(url, json=payload, timeout=180)
                    except Exception:
                        continue
                    
                    if resp.status_code == 429 or resp.status_code != 200:
                        continue
                    
                    saida = resp.json()
                    texto = saida["candidates"][0]["content"]["parts"][0]["text"]
                    return {
                        "id_aluno": id_aluno,
                        "nome_aluno": nome_aluno,
                        "sucesso": True,
                        "texto": texto,
                        "modelo": modelo,
                        "chave_usada": i + 1
                    }
            
            return {
                "id_aluno": id_aluno,
                "nome_aluno": nome_aluno,
                "sucesso": False,
                "erro": "Todas as chaves/modelos sem cota"
            }
        
        resultados = []
        with ThreadPoolExecutor(max_workers=4) as executor:
            futures = {executor.submit(corrigir_uma_prova, prova): prova for prova in provas}
            for future in as_completed(futures):
                resultado = future.result()
                resultados.append(resultado)
                status = "✅" if resultado.get('sucesso') else "❌"
                print(f"{status} [LOTE] {resultado.get('nome_aluno')}")
        
        resultados.sort(key=lambda r: r.get('id_aluno') or 0)
        
        sucessos = sum(1 for r in resultados if r.get('sucesso'))
        falhas = len(resultados) - sucessos
        
        print(f"📦 [LOTE] Concluído: {sucessos} sucesso(s), {falhas} falha(s)")
        
        return jsonify({
            "sucesso": True,
            "total": len(resultados),
            "sucessos": sucessos,
            "falhas": falhas,
            "resultados": resultados
        })
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 💾 NOVA: SALVAR CORREÇÃO DISSERTATIVA DETALHADA (Etapa 1!)
# ==========================================================
@app.route('/api/salvar_correcao_detalhada', methods=['POST'])
def salvar_correcao_detalhada():
    """
    Salva os detalhes da correção dissertativa (transcrição, justificativa, notas)
    na tabela correcoes_dissertativas_detalhadas.
    """
    try:
        dados = request.get_json() or {}
        id_aluno = dados.get('id_aluno')
        id_avaliacao = dados.get('id_avaliacao')
        modelo_usado = dados.get('modelo_usado', '')
        questoes = dados.get('questoes') or []
        
        if not id_aluno or not id_avaliacao:
            return jsonify({"sucesso": False, "erro": "Envie id_aluno e id_avaliacao"}), 400
        
        if not questoes:
            return jsonify({"sucesso": False, "erro": "Envie 'questoes' (lista)"}), 400
        
        # Deleta registros anteriores (pra evitar duplicatas)
        supabase.table("correcoes_dissertativas_detalhadas").delete() \
            .eq("id_aluno", id_aluno) \
            .eq("id_avaliacao", id_avaliacao) \
            .execute()
        
        # Insere os novos registros
        registros = []
        for q in questoes:
            registros.append({
                "id_aluno": id_aluno,
                "id_avaliacao": id_avaliacao,
                "numero_questao": q.get('numero'),
                "enunciado": q.get('enunciado', ''),
                "transcricao": q.get('transcricao', ''),
                "nota_sugerida_ia": q.get('nota_sugerida_ia'),
                "nota_final": q.get('nota_final'),
                "valor_questao": q.get('valor_questao'),
                "justificativa": q.get('justificativa', ''),
                "revisar": q.get('revisar', False),
                "modelo_usado": modelo_usado
            })
        
        supabase.table("correcoes_dissertativas_detalhadas").insert(registros).execute()
        
        print(f"💾 [DETALHE] {len(registros)} questões salvas (aluno {id_aluno}, prova {id_avaliacao})")
        
        return jsonify({
            "sucesso": True,
            "mensagem": f"{len(registros)} questões salvas com detalhes!",
            "total": len(registros)
        })
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 📊 NOVA: SALVAR ESTATÍSTICAS DE PRECISÃO (Etapa 3!)
# ==========================================================
@app.route('/api/estatisticas/salvar', methods=['POST'])
def salvar_estatisticas():
    """Salva estatísticas de precisão de uma sessão de correção."""
    try:
        dados = request.get_json() or {}
        registro = {
            "id_avaliacao": dados.get('id_avaliacao'),
            "total_provas": dados.get('total_provas', 0),
            "concordancias": dados.get('concordancias', 0),
            "ajustes_pequenos": dados.get('ajustes_pequenos', 0),
            "ajustes_grandes": dados.get('ajustes_grandes', 0),
            "falhas_ia": dados.get('falhas_ia', 0),
            "tempo_total_minutos": dados.get('tempo_total_minutos', 0)
        }
        
        supabase.table("estatisticas_precisao").insert(registro).execute()
        
        return jsonify({
            "sucesso": True,
            "mensagem": "Estatísticas salvas!"
        })
    except Exception as e:
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/api/estatisticas/<int:id_avaliacao>', methods=['GET'])
def get_estatisticas(id_avaliacao):
    """Retorna estatísticas de precisão de uma avaliação."""
    try:
        resp = supabase.table("estatisticas_precisao") \
            .select("*") \
            .eq("id_avaliacao", id_avaliacao) \
            .execute()
        return jsonify({"sucesso": True, "estatisticas": resp.data or []})
    except Exception as e:
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 📄 NOVA: RELATÓRIO PDF DO ALUNO (Etapa 2!)
# ==========================================================
@app.route('/api/relatorio/aluno/<int:id_aluno>/<int:id_avaliacao>', methods=['GET'])
def gerar_relatorio_aluno(id_aluno, id_avaliacao):
    """Gera PDF com o feedback detalhado da correção de um aluno."""
    if not PDF_OK:
        return jsonify({"sucesso": False, "erro": "ReportLab não instalado"}), 500
    
    try:
        # Busca os dados do aluno
        r_aluno = supabase.table("alunos").select("*").eq("id", id_aluno).maybe_single().execute()
        if not r_aluno.data:
            return f"<h1>❌ Aluno {id_aluno} não encontrado!</h1>", 404
        aluno = r_aluno.data
        
        # Busca os dados da avaliação
        r_av = supabase.table("avaliacoes").select("*").eq("id", id_avaliacao).maybe_single().execute()
        avaliacao = r_av.data or {"nome": "Avaliação"}
        
        # Busca os detalhes da correção
        r_det = supabase.table("correcoes_dissertativas_detalhadas") \
            .select("*") \
            .eq("id_aluno", id_aluno) \
            .eq("id_avaliacao", id_avaliacao) \
            .order("numero_questao") \
            .execute()
        
        detalhes = r_det.data or []
        
        if not detalhes:
            # Fallback: relatório simples com a nota salva em "resultados"
            r_res = supabase.table("resultados").select("*") \
                .eq("id_aluno", id_aluno) \
                .eq("id_avaliacao", id_avaliacao) \
                .maybe_single().execute()
            if not r_res.data:
                return f"<h1>❌ Nenhuma correção salva para {aluno.get('nome_completo', 'Aluno')}!</h1>", 404
            res = r_res.data
            buf = io.BytesIO()
            doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=1.5*cm, leftMargin=1.5*cm,
                                    topMargin=1.5*cm, bottomMargin=1.5*cm)
            styles = getSampleStyleSheet()
            elementos = [
                Paragraph("📝 RELATÓRIO DE DESEMPENHO", styles['Title']),
                Paragraph(f"<b>Aluno(a):</b> {aluno.get('nome_completo', 'Sem nome')}", styles['Normal']),
                Paragraph(f"<b>Avaliação:</b> {avaliacao.get('nome', 'Avaliação')}", styles['Normal']),
                Paragraph(f"<b>Gerado em:</b> {datetime.now().strftime('%d/%m/%Y às %H:%M')}", styles['Normal']),
                Spacer(1, 16),
                Paragraph(f"<b>Nota:</b> {float(res.get('nota_bruta') or 0):.1f} de 10,0", styles['Heading3']),
                Paragraph(f"<b>Nível:</b> {res.get('nivel_saeb', '-')}", styles['Normal']),
                Paragraph(f"<b>Devolutiva:</b> {res.get('devolutiva', '-')}", styles['Normal']),
                Spacer(1, 16),
                Paragraph("<i>Observação: esta correção foi salva antes do registro detalhado por questão, "
                          "por isso não há transcrições e justificativas nesta prova.</i>", styles['Normal']),
            ]
            doc.build(elementos)
            buf.seek(0)
            nome_aluno_seguro = ''.join(c if c.isalnum() or c in (' ', '_', '-') else '_' for c in aluno.get('nome_completo', 'aluno'))
            timestamp = datetime.now().strftime('%d%m_%H%M')
            resposta = send_file(buf, mimetype='application/pdf', as_attachment=True,
                                 download_name=f'relatorio_{nome_aluno_seguro}_prova{id_avaliacao}_{timestamp}.pdf')
            resposta.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
            return resposta
        
        # Monta o PDF
        buf = io.BytesIO()
        doc = SimpleDocTemplate(
            buf,
            pagesize=A4,
            rightMargin=1.5*cm,
            leftMargin=1.5*cm,
            topMargin=1.5*cm,
            bottomMargin=1.5*cm
        )
        
        styles = getSampleStyleSheet()
        
        # Estilos customizados
        titulo_style = ParagraphStyle(
            'TituloCustom',
            parent=styles['Title'],
            fontSize=20,
            textColor=HexColor('#4A148C'),
            spaceAfter=12
        )
        
        cabecalho_style = ParagraphStyle(
            'CabecalhoCustom',
            parent=styles['Normal'],
            fontSize=11,
            textColor=HexColor('#333333'),
            spaceAfter=6
        )
        
        questao_style = ParagraphStyle(
            'QuestaoCustom',
            parent=styles['Heading3'],
            fontSize=13,
            textColor=HexColor('#FF6F00'),
            spaceBefore=12,
            spaceAfter=6
        )
        
        corpo_style = ParagraphStyle(
            'CorpoCustom',
            parent=styles['Normal'],
            fontSize=10,
            textColor=black,
            spaceAfter=4,
            leading=14
        )
        
        transcri_style = ParagraphStyle(
            'TranscriCustom',
            parent=styles['Normal'],
            fontSize=10,
            textColor=HexColor('#1A237E'),
            fontStyle='italic',
            spaceAfter=4,
            leading=13
        )
        
        justif_style = ParagraphStyle(
            'JustifCustom',
            parent=styles['Normal'],
            fontSize=10,
            textColor=HexColor('#555555'),
            spaceAfter=8,
            leading=13
        )
        
        elementos = []
        
        # CABEÇALHO
        elementos.append(Paragraph("📝 RELATÓRIO DE CORREÇÃO DISSERTATIVA", titulo_style))
        elementos.append(Paragraph(
            f"<b>Aluno(a):</b> {aluno.get('nome_completo', 'Sem nome')}",
            cabecalho_style
        ))
        elementos.append(Paragraph(
            f"<b>Avaliação:</b> {avaliacao.get('nome', 'Avaliação')}",
            cabecalho_style
        ))
        data_av = avaliacao.get('data_prova', '')
        if data_av:
            elementos.append(Paragraph(f"<b>Data da prova:</b> {data_av}", cabecalho_style))
        elementos.append(Paragraph(
            f"<b>Gerado em:</b> {datetime.now().strftime('%d/%m/%Y às %H:%M')}",
            cabecalho_style
        ))
        elementos.append(Spacer(1, 12))
        
        # RESUMO DA NOTA
        soma_final = sum(float(d.get('nota_final') or 0) for d in detalhes)
        soma_valor = sum(float(d.get('valor_questao') or 0) for d in detalhes)
        nota_10 = (soma_final * 10 / soma_valor) if soma_valor > 0 else 0
        
        resumo_data = [
            ['📊 RESUMO DA CORREÇÃO', ''],
            ['Total de questões:', str(len(detalhes))],
            ['Nota obtida:', f'{soma_final:.1f} de {soma_valor:.1f}'],
            ['Nota (escala 0-10):', f'{nota_10:.1f}'],
            ['Modelo de IA utilizado:', detalhes[0].get('modelo_usado', '-')],
        ]
        
        tabela_resumo = Table(resumo_data, colWidths=[8*cm, 8*cm])
        tabela_resumo.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#4A148C')),
            ('TEXTCOLOR', (0, 0), (-1, 0), white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, 0), 12),
            ('BACKGROUND', (0, 1), (-1, -1), HexColor('#F3E5F5')),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#9C27B0')),
            ('ALIGN', (0, 0), (-1, -1), 'LEFT'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        elementos.append(tabela_resumo)
        elementos.append(Spacer(1, 20))
        
        # DETALHES POR QUESTÃO
        elementos.append(Paragraph("📋 DETALHES POR QUESTÃO", titulo_style))
        
        for det in detalhes:
            num = det.get('numero_questao', '?')
            nota_s = det.get('nota_sugerida_ia', 0)
            nota_f = det.get('nota_final', 0)
            valor = det.get('valor_questao', 0)
            revisar = det.get('revisar', False)
            
            badge = " ⚠️ (professor ajustou)" if (nota_s != nota_f) else ""
            
            elementos.append(Paragraph(
                f"Questão {num} — Nota: {nota_f}/{valor}{badge}",
                questao_style
            ))
            
            enunciado = det.get('enunciado', '')
            if enunciado:
                elementos.append(Paragraph(f"<b>Enunciado:</b> {enunciado}", corpo_style))
            
            transcri = det.get('transcricao', '')
            if transcri:
                elementos.append(Paragraph(
                    f"<b>✍️ O que o aluno escreveu:</b><br/><i>\"{transcri}\"</i>",
                    transcri_style
                ))
            
            justif = det.get('justificativa', '')
            if justif:
                elementos.append(Paragraph(
                    f"<b>💡 Avaliação:</b> {justif}",
                    justif_style
                ))
            
            if revisar:
                elementos.append(Paragraph(
                    "<b>⚠️ Observação:</b> Raciocínio diferente — professor revisou.",
                    corpo_style
                ))
            
            elementos.append(Spacer(1, 8))
        
        # RODAPÉ
        elementos.append(Spacer(1, 20))
        elementos.append(Paragraph(
            "<i>Este relatório foi gerado automaticamente pelo OMR Sistema 2.0 com apoio de Inteligência Artificial (Gemini) e revisão do professor.</i>",
            ParagraphStyle('Rodape', parent=styles['Normal'], fontSize=9, textColor=HexColor('#777777'), alignment=TA_CENTER)
        ))
        
        doc.build(elementos)
        buf.seek(0)
        
        nome_aluno_seguro = ''.join(c if c.isalnum() or c in (' ', '_', '-') else '_' for c in aluno.get('nome_completo', 'aluno'))
        
        timestamp = datetime.now().strftime('%d%m_%H%M')
        nome_arquivo = f'relatorio_{nome_aluno_seguro}_prova{id_avaliacao}_{timestamp}.pdf'
        
        resposta = send_file(
            buf,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=nome_arquivo
        )
        resposta.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        resposta.headers['Pragma'] = 'no-cache'
        resposta.headers['Expires'] = '0'
        return resposta
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"<h1>❌ Erro ao gerar relatório: {e}</h1>", 500

# ==========================================================
# 📄 RELATÓRIO PDF DA TURMA (v2 — COMPLETO E PERFEITO!)
# ==========================================================
@app.route('/api/relatorio/turma/<int:id_turma>/<int:id_avaliacao>', methods=['GET'])
def gerar_relatorio_turma(id_turma, id_avaliacao):
    """Gera PDF completo com estatísticas, top 3 e alunos que precisam de atenção."""
    if not PDF_OK:
        return jsonify({"sucesso": False, "erro": "ReportLab não instalado"}), 500
    
    try:
        r_turma = supabase.table("turmas").select("*").eq("id", id_turma).maybe_single().execute()
        if not r_turma.data:
            return f"<h1>❌ Turma {id_turma} não encontrada!</h1>", 404
        turma = r_turma.data
        
        r_av = supabase.table("avaliacoes").select("*").eq("id", id_avaliacao).maybe_single().execute()
        avaliacao = r_av.data or {"nome": "Avaliação"}
        
        r_alunos = supabase.table("alunos").select("*").eq("id_turma", id_turma).order("numero_chamada").execute()
        alunos = r_alunos.data or []
        
        r_res = supabase.table("resultados").select("*").eq("id_avaliacao", id_avaliacao).execute()
        ids_alunos_turma = {a['id'] for a in alunos}
        resultados = {r['id_aluno']: r for r in (r_res.data or []) if r['id_aluno'] in ids_alunos_turma}
        
        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=1.5*cm, leftMargin=1.5*cm, topMargin=1.5*cm, bottomMargin=1.5*cm)
        
        styles = getSampleStyleSheet()
        titulo_style = ParagraphStyle(
            'TituloCustom', parent=styles['Title'],
            fontSize=18, textColor=HexColor('#4A148C'), spaceAfter=12
        )
        subtitulo_style = ParagraphStyle(
            'SubtituloCustom', parent=styles['Heading2'],
            fontSize=14, textColor=HexColor('#FF6F00'),
            spaceBefore=16, spaceAfter=8
        )
        
        elementos = []
        
        # ========== CABEÇALHO ==========
        elementos.append(Paragraph("📊 RELATÓRIO DE DESEMPENHO DA TURMA", titulo_style))
        elementos.append(Paragraph(
            f"<b>Turma:</b> {turma.get('nome')} | <b>Avaliação:</b> {avaliacao.get('nome')}",
            styles['Normal']
        ))
        elementos.append(Paragraph(
            f"<b>Gerado em:</b> {datetime.now().strftime('%d/%m/%Y às %H:%M')}",
            styles['Normal']
        ))
        elementos.append(Spacer(1, 16))
        
        # ========== LISTA DE ALUNOS ==========
        elementos.append(Paragraph("📋 LISTA DE ALUNOS", subtitulo_style))
        
        dados_tabela = [['Nº', 'Aluno', 'Nota', 'Nível']]
        
        for aluno in alunos:
            res = resultados.get(aluno['id'])
            nota = res.get('nota_bruta', '-') if res else '-'
            nivel = res.get('nivel_saeb', '-') if res else '-'
            
            if isinstance(nota, (int, float)):
                nota = f'{nota:.1f}'
            
            dados_tabela.append([
                str(aluno.get('numero_chamada', '-')),
                aluno.get('nome_completo', 'Sem nome'),
                str(nota),
                str(nivel)
            ])
        
        tabela = Table(dados_tabela, colWidths=[1.5*cm, 10*cm, 2.5*cm, 4*cm])
        tabela.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, 0), HexColor('#4A148C')),
            ('TEXTCOLOR', (0, 0), (-1, 0), white),
            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('ALIGN', (0, 0), (0, -1), 'CENTER'),
            ('ALIGN', (2, 0), (3, -1), 'CENTER'),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#9C27B0')),
            ('ROWBACKGROUNDS', (0, 1), (-1, -1), [white, HexColor('#F3E5F5')]),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
        ]))
        elementos.append(tabela)
        elementos.append(Spacer(1, 16))
        
        # ========== ESTATÍSTICAS GERAIS ==========
        total_alunos_turma = len(alunos)
        notas = [r.get('nota_bruta', 0) for r in resultados.values() if r.get('nota_bruta') is not None]
        alunos_que_fizeram = len(notas)
        alunos_que_faltaram = total_alunos_turma - alunos_que_fizeram
        percentual_participacao = (alunos_que_fizeram / total_alunos_turma * 100) if total_alunos_turma > 0 else 0
        
        elementos.append(Paragraph("📈 ESTATÍSTICAS GERAIS", subtitulo_style))
        
        stats_data = [
            ['Total de alunos na turma:', str(total_alunos_turma)],
            ['✅ Alunos que FIZERAM a prova:', str(alunos_que_fizeram)],
            ['❌ Alunos que NÃO fizeram:', str(alunos_que_faltaram)],
            ['📊 Percentual de participação:', f'{percentual_participacao:.1f}%'],
        ]
        
        if notas:
            media = sum(notas) / len(notas)
            maior = max(notas)
            menor = min(notas)
            stats_data.extend([
                ['Média da turma:', f'{media:.2f}'],
                ['Maior nota:', f'{maior:.2f}'],
                ['Menor nota:', f'{menor:.2f}'],
            ])
        
        tabela_stats = Table(stats_data, colWidths=[8*cm, 5*cm])
        tabela_stats.setStyle(TableStyle([
            ('BACKGROUND', (0, 0), (-1, -1), HexColor('#FFF3E0')),
            ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#FF6F00')),
            ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
            ('FONTSIZE', (0, 0), (-1, -1), 10),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LEFTPADDING', (0, 0), (-1, -1), 10),
        ]))
        elementos.append(tabela_stats)
        
        if notas:
            # ========== DISTRIBUIÇÃO DE NOTAS (GRÁFICO VISUAL) ==========
            elementos.append(Spacer(1, 16))
            elementos.append(Paragraph("📊 DISTRIBUIÇÃO DE NOTAS", subtitulo_style))
            
            # Classifica cada aluno numa faixa
            avancado = [n for n in notas if n >= 8]
            adequado = [n for n in notas if 6 <= n < 8]
            basico = [n for n in notas if 4 <= n < 6]
            abaixo = [n for n in notas if n < 4]
            
            max_count = max(len(avancado), len(adequado), len(basico), len(abaixo)) or 1
            
            def barra(count, cor):
                """Gera uma 'barra' visual com blocos coloridos."""
                bloco_count = int((count / max_count) * 15) or (1 if count > 0 else 0)
                return Paragraph(
                    f'<font color="{cor}">{"█" * bloco_count}</font> {count}',
                    ParagraphStyle('Barra', parent=styles['Normal'], fontSize=12)
                )
            
            dist_data = [
                ['Faixa de nota', 'Nível', 'Alunos', 'Distribuição'],
                ['8 a 10', 'Avançado', str(len(avancado)), barra(len(avancado), '#2E7D32')],
                ['6 a 8', 'Adequado', str(len(adequado)), barra(len(adequado), '#388E3C')],
                ['4 a 6', 'Básico', str(len(basico)), barra(len(basico), '#F57C00')],
                ['0 a 4', 'Abaixo do Básico', str(len(abaixo)), barra(len(abaixo), '#C62828')],
            ]
            
            tabela_dist = Table(dist_data, colWidths=[3*cm, 4*cm, 2*cm, 8*cm])
            tabela_dist.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), HexColor('#4A148C')),
                ('TEXTCOLOR', (0, 0), (-1, 0), white),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 10),
                ('ALIGN', (0, 0), (2, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#9C27B0')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [white, HexColor('#F3E5F5')]),
                ('TOPPADDING', (0, 0), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ]))
            elementos.append(tabela_dist)
            
            # ========== TOP 3 MELHORES ALUNOS ==========
            elementos.append(Spacer(1, 16))
            elementos.append(Paragraph("🏆 TOP 3 MELHORES NOTAS", subtitulo_style))
            
            # Ordena resultados por nota (decrescente)
            ranking = []
            for aluno in alunos:
                res = resultados.get(aluno['id'])
                if res and res.get('nota_bruta') is not None:
                    ranking.append({
                        'nome': aluno.get('nome_completo', 'Aluno'),
                        'nota': float(res.get('nota_bruta', 0)),
                        'num': aluno.get('numero_chamada', '-')
                    })
            ranking.sort(key=lambda x: x['nota'], reverse=True)
            top3 = ranking[:3]
            
            medalhas = ['🥇', '🥈', '']
            top_data = [['Posição', 'Aluno', 'Nota']]
            for i, aluno in enumerate(top3):
                top_data.append([
                    f'{medalhas[i]} {i+1}º lugar',
                    aluno['nome'],
                    f'{aluno["nota"]:.2f}'
                ])
            
            tabela_top = Table(top_data, colWidths=[3.5*cm, 10.5*cm, 3*cm])
            tabela_top.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), HexColor('#FFD700')),
                ('TEXTCOLOR', (0, 0), (-1, 0), black),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, -1), 11),
                ('ALIGN', (0, 0), (0, -1), 'CENTER'),
                ('ALIGN', (2, 0), (2, -1), 'CENTER'),
                ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#FFA000')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor('#FFF9C4'), white]),
                ('TOPPADDING', (0, 0), (-1, -1), 8),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
            ]))
            elementos.append(tabela_top)
            
            # ========== ALUNOS QUE PRECISAM DE ATENÇÃO ==========
            alunos_atencao = []
            for aluno in alunos:
                res = resultados.get(aluno['id'])
                if res and res.get('nota_bruta') is not None:
                    nota = float(res.get('nota_bruta', 0))
                    if nota < 4:
                        alunos_atencao.append({
                            'nome': aluno.get('nome_completo', 'Aluno'),
                            'nota': nota,
                            'nivel': res.get('nivel_saeb', 'Abaixo do Básico')
                        })
            
            if alunos_atencao:
                alunos_atencao.sort(key=lambda x: x['nota'])
                
                elementos.append(Spacer(1, 16))
                elementos.append(Paragraph(
                    f"⚠️ ALUNOS QUE PRECISAM DE ATENÇÃO ({len(alunos_atencao)})",
                    subtitulo_style
                ))
                
                atencao_data = [['Aluno', 'Nota', 'Nível']]
                for a in alunos_atencao:
                    atencao_data.append([
                        a['nome'],
                        f'{a["nota"]:.2f}',
                        a['nivel']
                    ])
                
                tabela_atencao = Table(atencao_data, colWidths=[10*cm, 3*cm, 4*cm])
                tabela_atencao.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), HexColor('#C62828')),
                    ('TEXTCOLOR', (0, 0), (-1, 0), white),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('FONTSIZE', (0, 0), (-1, -1), 10),
                    ('ALIGN', (1, 0), (2, -1), 'CENTER'),
                    ('GRID', (0, 0), (-1, -1), 0.5, HexColor('#EF5350')),
                    ('ROWBACKGROUNDS', (0, 1), (-1, -1), [HexColor('#FFEBEE'), white]),
                    ('TOPPADDING', (0, 0), (-1, -1), 6),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
                ]))
                elementos.append(tabela_atencao)
                
                elementos.append(Spacer(1, 8))
                elementos.append(Paragraph(
                    "<i>💡 Sugestão: Agendar atendimento individualizado e reforço específico para estes alunos.</i>",
                    ParagraphStyle('Sugestao', parent=styles['Normal'], fontSize=9,
                                   textColor=HexColor('#555555'), alignment=TA_LEFT)
                ))
        
        # ========== RODAPÉ ==========
        elementos.append(Spacer(1, 20))
        elementos.append(Paragraph(
            "<i>Este relatório foi gerado automaticamente pelo OMR Sistema 2.0.</i>",
            ParagraphStyle('Rodape', parent=styles['Normal'], fontSize=9,
                           textColor=HexColor('#777777'), alignment=TA_CENTER)
        ))
        
        doc.build(elementos)
        buf.seek(0)
        
        nome_turma_seguro = ''.join(
            c if c.isalnum() or c in (' ', '_', '-') else '_'
            for c in turma.get('nome', 'turma')
        )
        
        timestamp = datetime.now().strftime('%d%m_%H%M')
        nome_arquivo = f'relatorio_turma_{nome_turma_seguro}_prova{id_avaliacao}_{timestamp}.pdf'
        
        resposta = send_file(
            buf,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=nome_arquivo
        )
        resposta.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        resposta.headers['Pragma'] = 'no-cache'
        resposta.headers['Expires'] = '0'
        return resposta
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"<h1>❌ Erro ao gerar relatório: {e}</h1>", 500

# ==========================================================
# 🧠 SITUAÇÃO 1: GERAR QUESTÕES E IDENTIFICAR HABILIDADES
# ==========================================================
def _gemini_chamar(payload):
    """Chama o Gemini com a matriz anti-cota. Retorna (texto, modelo, chave) ou (None, erro)."""
    ultimo_erro = None
    for modelo in GEMINI_MODELOS:
        for i, chave in enumerate(GEMINI_CHAVES):
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{modelo}:generateContent?key={chave}"
            try:
                resp = rq_http.post(url, json=payload, timeout=180)
            except Exception as e:
                ultimo_erro = f"Chave {i+1}/{modelo}: rede ({e})"
                continue
            if resp.status_code == 429:
                ultimo_erro = f"Chave {i+1}/{modelo}: 429"
                continue
            if resp.status_code != 200:
                ultimo_erro = f"Chave {i+1}/{modelo}: {resp.status_code}"
                continue
            saida = resp.json()
            texto = saida["candidates"][0]["content"]["parts"][0]["text"]
            return texto, modelo, i + 1
    return None, ultimo_erro


def _extrair_json_array(texto):
    """Extrai um array JSON mesmo se a IA vier com texto extra."""
    t = (texto or '').strip()
    i = t.find('[')
    f = t.rfind(']')
    if i == -1 or f == -1 or f <= i:
        return []
    try:
        arr = jsonlib.loads(t[i:f + 1])
        return arr if isinstance(arr, list) else []
    except Exception:
        return []

@app.route('/api/matriz', methods=['GET'])
def buscar_matriz():
    try:
        # 1. Pegar os parâmetros que o site enviou
        fonte_param = request.args.get('fonte', 'CP')
        ano_param = request.args.get('ano')
        disciplina_param = request.args.get('disciplina')
        
        # 2. Iniciar a consulta na tabela matriz_curricular
        query = supabase.table("matriz_curricular").select("codigo, habilidade, tema, objetos_de_conhecimento, componente, ano")
        
        # 3. 🚨 MAPEAMENTO À PROVA DE ERROS (Fuzzy Matching)
        # Se o frontend mandar 'CP' ou 'Currículo Paulista', buscamos por qualquer variação no banco
        if fonte_param in ['CP', 'Currículo Paulista', 'Curriculo Paulista']:
            # O .in_() busca por QUALQUER UM desses valores na coluna 'fonte'
            query = query.in_('fonte', ['CP', 'Currículo Paulista', 'Curriculo Paulista', 'CP - Currículo Paulista'])
            
        elif fonte_param in ['BNCC', 'SAEB', 'Descritores SAEB']:
            query = query.in_('fonte', ['SAEB', 'BNCC', 'Descritores SAEB'])
            
        else:
            query = query.eq('fonte', fonte_param)
            
        # 4. Filtrar pelo ano (garantindo que seja texto)
        if ano_param:
            query = query.eq('ano', str(ano_param))
            
        # 5. Filtrar pela matéria (componente)
        if disciplina_param:
            query = query.eq('componente', disciplina_param)
            
        # 6. Executar a consulta
        response = query.execute()
        
        # 7. Retornar os dados
        if response.data and len(response.data) > 0:
            return jsonify({"sucesso": True, "itens": response.data})
        else:
            # Mensagem de erro detalhada para o console do navegador
            return jsonify({
                "sucesso": False, 
                "erro": f"Nenhum dado encontrado. Filtros usados: Fonte='{fonte_param}', Ano='{ano_param}', Disciplina='{disciplina_param}'"
            }), 404
            
    except Exception as e:
        print(f"❌ ERRO NO BACKEND (buscar_matriz): {e}")
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/api/gerar_questoes', methods=['POST'])
def gerar_questoes():
    """✨ IA cria questões (dissertativas ou objetivas) alinhadas à habilidade/descritor escolhido."""
    try:
        dados = request.get_json() or {}
        codigos = dados.get('codigos') or []
        fonte = dados.get('fonte', 'Currículo Paulista')
        fonte_db = 'Currículo Paulista' if fonte == 'Currículo Paulista' else fonte
        componente = dados.get('componente', 'Matemática')
        ano = dados.get('ano', 6)
        quantidade = max(1, min(5, int(dados.get('quantidade', 1))))
        dificuldade = dados.get('dificuldade', 'média')
        contexto = (dados.get('contexto') or '').strip()
        valor_padrao = float(dados.get('valor_padrao', 2.0))
        
        # Novos parâmetros para múltipla escolha
        tipo_questao = dados.get('tipo', 'aberta') # 'aberta' ou 'objetiva'
        num_alternativas = int(dados.get('num_alternativas', 4)) # 3, 4 ou 5

        if not codigos:
            return jsonify({"sucesso": False, "erro": "Escolha ao menos uma habilidade/descritor"}), 400

        # Busca as descrições oficiais na matriz
        resp = supabase.table("matriz_curricular").select("*") \
            .in_("codigo", codigos).eq("fonte", fonte_db).execute()
        itens = resp.data or []
        if not itens:
            return jsonify({"sucesso": False, "erro": "Códigos não encontrados na matriz"}), 404

        lista = "\n".join(f"- {it['codigo']} ({it['tema']}): {it['habilidade']}" for it in itens)
        ctx = f"\nContexto pedido pelo professor: {contexto}" if contexto else ""

        # LÓGICA DO PROMPT (A MÁGICA ACONTECE AQUI!)
        if tipo_questao == 'objetiva':
            letras = ", ".join([chr(65+i) for i in range(num_alternativas)]) # Gera A, B, C, D...
            prompt = (
                f"Você é um professor especialista em {componente} do {ano}º ano do Ensino Fundamental, "
                f"alinhado ao Currículo Paulista e às matrizes de referência do SAEB.\n"
                f"Crie {quantidade} questão(ões) de MÚLTIPLA ESCOLHA INÉDITA(s) e contextualizadas para CADA habilidade/descritor da lista abaixo.\n"
                f"Dificuldade: {dificuldade}.{ctx}\n"
                f"Regras obrigatórias:\n"
                f"- Enunciado claro, com todos os dados necessários e uma demanda principal única.\n"
                f"- Linguagem adequada a estudantes do {ano}º ano.\n"
                f"- Exatamente {num_alternativas} alternativas ({letras}), sendo apenas UMA correta.\n"
                f"- As alternativas incorretas devem ser plausíveis (distratores).\n"
                f"HABILIDADES/DESCRITORES:\n{lista}\n\n"
                f"Responda SOMENTE um array JSON válido no formato:\n"
                f'[{{"codigo":"...","enunciado":"...","alternativas":{{"A":"texto da A","B":"texto da B","C":"texto da C","D":"texto da D"}},"gabarito":"A","valor":{valor_padrao}}}]'
            )
        else:
            # Prompt original para questões abertas (dissertativas)
            prompt = (
                f"Você é um professor especialista em {componente} do {ano}º ano do Ensino Fundamental, "
                f"alinhado ao Currículo Paulista e às matrizes de referência do SAEB.\n"
                f"Crie {quantidade} questão(ões) dissertativa(s) INÉDITA(s) e contextualizadas para CADA habilidade/descritor da lista abaixo.\n"
                f"Dificuldade: {dificuldade}.{ctx}\n"
                f"Regras obrigatórias:\n"
                f"- Enunciado claro, com todos os dados necessários e uma demanda principal única.\n"
                f"- Linguagem adequada a estudantes do {ano}º ano.\n"
                f"- Resposta esperada completa, mostrando o raciocínio/cálculos.\n"
                f"- Critérios de correção explicando o que vale nota parcial.\n"
                f"HABILIDADES/DESCRITORES:\n{lista}\n\n"
                f"Responda SOMENTE um array JSON válido no formato:\n"
                f'[{{"codigo":"...","enunciado":"...","resposta_esperada":"...","criterios":"...","valor":{valor_padrao}}}]'
            )

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.8, "responseMimeType": "application/json"},
        }
        texto, modelo, chave = _gemini_chamar(payload)
        if texto is None:
            return jsonify({"sucesso": False, "erro": f"Sem cota em todas as chaves: {chave}"}), 429

        questoes = _extrair_json_array(texto)
        if not questoes:
            return jsonify({"sucesso": False, "erro": "A IA não retornou questões válidas"}), 502

        print(f"✨ [GERAR] {len(questoes)} questão(ões) criadas com {modelo} (chave {chave})")
        return jsonify({
            "sucesso": True,
            "questoes": questoes,
            "modelo": modelo,
            "chave_usada": chave,
        })


    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/api/identificar_habilidade', methods=['POST'])
def identificar_habilidade():
    try:
        from flask import request
        data = request.json
        texto = data.get("texto", "")
        fonte = data.get("fonte", "Currículo Paulista")
        componente = data.get("componente", "Matemática")
        ano = data.get("ano", 6)
        
        # AQUI VOCÊ COLOCA SUA CHAMADA REAL À IA
        resultados = [
            {
                "codigo": "D25", 
                "aderencia": 95, 
                "justificativa": "A questão aborda a interpretação de enunciados, típica deste descritor."
            }
        ]
        
        return {"sucesso": True, "resultados": resultados}
    except Exception as e:
        return {"sucesso": False, "erro": str(e)}

# ==========================================================
# 🚀 NOVO: PLANEJADOR DE AULA PASSO A PASSO COM IA
# ==========================================================
@app.route('/api/gerar_plano_aula', methods=['POST'])
def gerar_plano_aula():
    try:
        dados = request.get_json() or {}
        tema = dados.get('tema', '')
        material = dados.get('material', '')
        perfil_turma = dados.get('perfil_turma', '')
        duracao = dados.get('duracao', '50 minutos')

        if not tema:
            return jsonify({"sucesso": False, "erro": "O tema da aula é obrigatório."}), 400

        prompt = (
            f"Você é um coordenador pedagógico especialista. Crie um Plano de Aula detalhado e prático.\n\n"
            f"TEMA DA AULA: {tema}\n"
            f"MATERIAL DIDÁTICO DISPONÍVEL: {material}\n"
            f"PERFIL DA TURMA (Dados do Diagnóstico): {perfil_turma}\n"
            f"DURAÇÃO DA AULA: {duracao}\n\n"
            f"Responda APENAS em formato JSON válido com esta estrutura exata:\n"
            f'{{"objetivos": ["objetivo 1", "objetivo 2"], '
            f'"passo_a_passo": [{{"tempo": "10 min", "etapa": "Introdução", "acao": "O que o professor deve fazer nesta etapa"}}], '
            f'"avaliacao": "Como avaliar a aprendizagem nesta aula", '
            f'"tarefa_casa": "Sugestão de tarefa de casa"}}'
        )

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
        }

        texto, modelo, chave = _gemini_chamar(payload)
        
        if texto is None:
            return jsonify({"sucesso": False, "erro": f"Sem cota em todas as chaves: {chave}"}), 429

        try:
            texto_limpo = texto.replace("```json", "").replace("```", "").strip()
            resposta_ia = jsonlib.loads(texto_limpo)
        except Exception:
            resposta_ia = {"objetivos": [texto], "passo_a_passo": [], "avaliacao": "-", "tarefa_casa": "-"}

        print(f"🚀 [PLANO DE AULA] Gerado para o tema: {tema} com {modelo}")
        
        return jsonify({
            "sucesso": True,
            "plano": resposta_ia,
            "modelo": modelo
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 🤖 NOVA: GERAÇÃO DE PLANO DE INTERVENÇÃO INDIVIDUALIZADO
# ==========================================================

def _extrair_json_obj(texto):
    """Extrai um objeto JSON mesmo se a IA vier com texto extra/markdown."""
    t = (texto or '').strip()
    
    # Remove markdown code blocks
    t = t.replace('```json', '').replace('```', '').strip()
    
    # Encontra o primeiro { e o último }
    i = t.find('{')
    f = t.rfind('}')
    
    if i == -1 or f == -1 or f <= i:
        return None
    
    json_str = t[i:f + 1]
    
    try:
        obj = jsonlib.loads(json_str)
        return obj if isinstance(obj, dict) else None
    except Exception as e:
        print(f"❌ Falha ao parsear JSON: {e}")
        print(f"Texto extraído: {json_str[:300]}")
        return None


@app.route('/api/gerar_intervencao_individual', methods=['POST'])
def api_gerar_intervencao():
    """
    Recebe: { id_aluno (int), id_avaliacao (int), contexto_extra (str) }
    Gera plano personalizado baseado nos erros recentes.
    """
    try:
        dados = request.get_json() or {}
        id_aluno = dados.get('id_aluno')
        id_avaliacao = dados.get('id_avaliacao')
        contexto_extra = dados.get('contexto_extra', '')
        
        if not id_aluno or not id_avaliacao:
            return jsonify({"sucesso": False, "erro": "ID do Aluno e Prova são obrigatórios."}), 400

        try:
            id_aluno = int(id_aluno)
            id_avaliacao = int(id_avaliacao)
        except ValueError:
            return jsonify({"sucesso": False, "erro": "IDs inválidos (devem ser números)."}), 400

        # 1. BUSCAR DADOS DO ALUNO
        r_aluno = supabase.table("alunos").select("nome_completo, numero_chamada, id_turma").eq("id", id_aluno).maybe_single().execute()
        if not r_aluno.data:
            return jsonify({"sucesso": False, "erro": "Aluno não encontrado."}), 404
        
        nome_aluno = r_aluno.data.get('nome_completo', 'Aluno Desconhecido')
        id_turma = r_aluno.data.get('id_turma')

        # Busca o ano da turma para calibrar a dificuldade
        ano_serie = 6  # padrão
        if id_turma:
            r_turma = supabase.table("turmas").select("nome").eq("id", id_turma).maybe_single().execute()
            if r_turma.data:
                import re
                m = re.search(r'(\d)', r_turma.data.get('nome', ''))
                if m:
                    ano_serie = int(m.group(1))

        # 2. BUSCAR ERROS EM QUESTÕES OBJETIVAS (com MAIS detalhes)
        r_obj = supabase.table("respostas") \
            .select("id_questao, correta, resposta_aluno") \
            .eq("id_aluno", id_aluno) \
            .eq("id_avaliacao", id_avaliacao) \
            .eq("correta", False) \
            .limit(5) \
            .execute()
        
        lista_erros_texto = []
        descritores_unicos = set()  # 🆕 Para saber quais habilidades estão fracas
        
        if r_obj.data:
            for q in r_obj.data:
                det_q = supabase.table("questoes") \
                    .select("numero, descritor, habilidade, enunciado, gabarito, valor") \
                    .eq("id", q['id_questao']) \
                    .maybe_single().execute()
                
                if det_q.data:
                    desc = det_q.data.get('descritor') or det_q.data.get('habilidade') or ""
                    enunciado_completo = det_q.data.get('enunciado') or ""
                    gabarito = det_q.data.get('gabarito') or ""
                    resposta_aluno = q.get('resposta_aluno') or "não respondeu"
                    
                    # 🆕 Registra o descritor único para análise
                    if desc:
                        descritores_unicos.add(desc)
                    
                    # 🆕 Mensagem RICA para a IA
                    if desc:
                        lista_erros_texto.append(
                            f"- QUESTÃO OBJETIVA {det_q.data.get('numero')} | Descritor/Habilidade: {desc}\n"
                            f"  Enunciado completo: \"{enunciado_completo[:200]}\"\n"
                            f"  Resposta do aluno: \"{resposta_aluno}\" | Gabarito correto: \"{gabarito}\""
                        )
                    else:
                        lista_erros_texto.append(
                            f"- QUESTÃO OBJETIVA {det_q.data.get('numero')} (sem descritor cadastrado)\n"
                            f"  Enunciado: \"{enunciado_completo[:200]}\"\n"
                            f"  Resposta do aluno: \"{resposta_aluno}\" | Gabarito: \"{gabarito}\""
                        )

        # 3. BUSCAR ERROS EM QUESTÕES DISSERTATIVAS (com MAIS detalhes)
        r_dis = supabase.table("correcoes_dissertativas_detalhadas") \
            .select("numero_questao, enunciado, justificativa, nota_final, valor_questao, transcricao") \
            .eq("id_aluno", id_aluno) \
            .eq("id_avaliacao", id_avaliacao) \
            .lt("nota_final", 5.0) \
            .limit(3) \
            .execute()

        if r_dis.data:
            for d in r_dis.data:
                just_short = (d.get('justificativa') or "Sem justificativa")[:150]
                transcricao = (d.get('transcricao') or "")[:150]
                enunciado_dis = (d.get('enunciado') or "")[:200]
                
                lista_erros_texto.append(
                    f"- QUESTÃO DISSERTATIVA {d['numero_questao']} | Nota: {d['nota_final']}/{d['valor_questao']}\n"
                    f"  Enunciado: \"{enunciado_dis}\"\n"
                    f"  O que o aluno escreveu: \"{transcricao}\"\n"
                    f"  Motivo da nota baixa: \"{just_short}\""
                )

        # 🆕 LOG CRÍTICO PARA DEBUG (veja isso nos logs do Render!)
        print(f"🔍 [INTERVENÇÃO] Aluno: {nome_aluno} | Ano: {ano_serie}º")
        print(f"🔍 [INTERVENÇÃO] Descritores fracos detectados: {list(descritores_unicos)}")
        print(f"🔍 [INTERVENÇÃO] Total de erros encontrados: {len(lista_erros_texto)}")
        print(f"🔍 [INTERVENÇÃO] Detalhes dos erros:\n{chr(10).join(lista_erros_texto)[:1000]}")

        if not lista_erros_texto:
            return jsonify({
                "sucesso": True, 
                "dados": {
                    "foco_principal": "Nenhum erro crítico recente detectado.",
                    "atividades": [{
                        "titulo": "Revisão Livre",
                        "tipo": "reflexiva",
                        "enunciado": "O aluno está indo bem! Proponha um desafio extra ou peça para ele explicar um conceito difícil para um colega.",
                        "gabarito_explicado": "Atividade de consolidação."
                    }]
                },
                "modelo": "fallback"
            })

        erros_texto = "\n\n".join(lista_erros_texto)
        descritores_str = ", ".join(descritores_unicos) if descritores_unicos else "descritores não cadastrados"

        # 🆕 BUSCAR MEMÓRIA DO ALUNO (Versão Blindada - nunca dá erro)
        memoria = {
            "estilo_aprendizagem": "não identificado",
            "interesses": "",
            "total_planos_gerados": 0,
            "historico_erros": []
        }
        
        try:
            memoria_resp = supabase.table("memoria_alunos").select("*").eq("id_aluno", id_aluno).maybe_single().execute()
            
            if memoria_resp is not None and memoria_resp.data is not None:
                memoria = memoria_resp.data
                print(f"🧠 [MEMÓRIA] Encontrada para aluno {nome_aluno}")
            else:
                print(f"🧠 [MEMÓRIA] Aluno {nome_aluno} ainda não tem memória (primeiro plano)")
                
        except Exception as e_memoria:
            print(f"⚠️ [MEMÓRIA] Erro ao buscar (continuando sem memória): {e_memoria}")
        
        print(f"🧠 [MEMÓRIA] Estilo: {memoria.get('estilo_aprendizagem')} | Interesses: {memoria.get('interesses')}")

        # 4. PROMPT MESTRE TURBINADO COM MEMÓRIA (Personalização Real)
        prompt_mestre = f"""
Você é um Tutor Pedagógico Especialista em Educação Básica Brasileira (Currículo Paulista e SAEB), com foco em ensino personalizado e adaptativo.

═══════════════════════════════════════
DADOS DO ALUNO
═══════════════════════════════════════
ALUNO: {nome_aluno}
ANO ESCOLAR: {ano_serie}º ano do Ensino Fundamental

🧠 MEMÓRIA PEDAGÓGICA DO ALUNO (USE ISSO!):
- Estilo de aprendizagem: {memoria.get('estilo_aprendizagem', 'não identificado')}
- Interesses pessoais: {memoria.get('interesses', 'não identificados')}
- Total de planos já gerados para este aluno: {memoria.get('total_planos_gerados', 0)}
- Últimos erros registrados: {jsonlib.dumps(memoria.get('historico_erros', [])[-3:], ensure_ascii=False)}

CONTEXTO EXTRA DO PROFESSOR: "{contexto_extra if contexto_extra else 'nenhum'}"

═══════════════════════════════════════
ERROS ESPECÍFICOS DESTA PROVA
═══════════════════════════════════════
{erros_texto}

═══════════════════════════════════════
SUA TAREFA: CRIAR 3 ATIVIDADES DE RECUPERAÇÃO
═══════════════════════════════════════

⚠️ REGRAS OBRIGATÓRIAS DE PERSONALIZAÇÃO (NÃO IGNORE):
1. USE OS INTERESSES: Se o aluno tem interesses (futebol, games, música, etc.), o enunciado da atividade DEVE ser contextualizado com esse tema. Ex: Se gosta de futebol, o problema de matemática deve ser sobre campeonato.
2. ADAPTE AO ESTILO: 
   - Se 'visual': Inclua instruções como "Desenhe um esquema..." ou "Observe o gráfico...".
   - Se 'auditivo': Use diálogos ou peça para "Explicar em voz alta para um colega".
   - Se 'cinestésico': Proponha atividades com materiais concretos ou movimento.
3. PROGRESSÃO: Se `Total de planos já gerados` for maior que 0, mencione no enunciado: "Como você já praticou isso antes, agora vamos tentar um desafio um pouco diferente...".
4. FOCO NO DESCRITOR: O campo "foco_principal" deve citar explicitamente o código do descritor/habilidade (ex: D25).
5. CADA atividade deve focar em UM erro diferente da lista acima.

⚠️ REGRAS DE FORMATO (CRÍTICO):
1. Responda APENAS com JSON válido.
2. SEM markdown, SEM ```json, SEM texto antes ou depois.
3. Comece diretamente com {{ e termine com }}.

FORMATO EXATO DE SAÍDA:
{{
"foco_principal": "Recuperação do Descritor [CÓDIGO], utilizando o interesse do aluno em [INTERESSE] para facilitar a compreensão.",
"atividades": [
    {{
    "titulo": "Nome criativo usando o interesse do aluno",
    "tipo": "objetiva",
    "enunciado": "Enunciado completo, contextualizado com o interesse e adaptado ao estilo de aprendizagem.",
    "gabarito_explicado": "Resolução passo a passo clara para o professor."
    }},
    {{
    "titulo": "Nome criativo usando o interesse do aluno",
    "tipo": "pratica",
    "enunciado": "Atividade prática ou com material concreto, baseada no segundo erro.",
    "gabarito_explicado": "Resolução passo a passo clara para o professor."
    }},
    {{
    "titulo": "Nome criativo usando o interesse do aluno",
    "tipo": "reflexiva",
    "enunciado": "Atividade de explicação ou diálogo, baseada no terceiro erro.",
    "gabarito_explicado": "O que o professor deve observar na resposta do aluno."
    }}
]
}}

COMECE DIRETAMENTE COM {{ E TERMINE COM }}. NADA MAIS.
"""

        payload = {
            "contents": [{"parts": [{"text": prompt_mestre}]}],
            "generationConfig": {
                "temperature": 0.7, 
                "responseMimeType": "application/json"
            },
        }

        # 5. CHAMAR GEMINI
        texto_resp, modelo_usado, chave_usada = _gemini_chamar(payload)
        
        if texto_resp is None:
            return jsonify({"sucesso": False, "erro": "Falha na comunicação com a IA (cota ou rede). Tente novamente."}), 500

        print(f"📥 RESPOSTA BRUTA DA IA (primeiros 500 chars): {texto_resp[:500]}")

        # 6. VALIDAR E SALVAR NO BANCO (COM PARSING ROBUSTO)
        try:
            data_plan = _extrair_json_obj(texto_resp)
            
            if data_plan is None:
                raise ValueError("Não foi possível extrair JSON válido da resposta")
            
            # Validação mínima da estrutura
            if "atividades" not in data_plan or not isinstance(data_plan["atividades"], list):
                raise ValueError("Estrutura inválida: falta campo 'atividades'")
            
            if "foco_principal" not in data_plan:
                data_plan["foco_principal"] = "Análise de dificuldades do aluno"
            
            # Garante que tem pelo menos 1 atividade
            if len(data_plan["atividades"]) == 0:
                raise ValueError("Nenhuma atividade gerada")
            
            insert_res = supabase.table("intervencoes_geradas").insert({
                "id_aluno": id_aluno,
                "id_professor": None, 
                "id_avaliacao": id_avaliacao,
                "foco_principal": data_plan.get("foco_principal"),
                "contexto_extra": contexto_extra,
                "conteudo_json": data_plan,
                "status": "pendente"
            }).execute()
            
            print(f"✅ [INTERVENÇÃO] Plano gerado e salvo para {nome_aluno}")

            # ============================================
            # 🆕 ATUALIZAR MEMÓRIA DO ALUNO (ANTES do return!)
            # ============================================
            try:
                print(f"🎯 [MEMÓRIA] Iniciando salvamento para aluno {id_aluno}...")
                
                erros_para_memoria = [{
                    "data": datetime.now().isoformat(),
                    "descritores": list(descritores_unicos),
                    "id_avaliacao": id_avaliacao
                }]
                
                # Busca memória existente (com proteção total)
                mem_check = None
                try:
                    mem_check = supabase.table("memoria_alunos") \
                        .select("id, total_planos_gerados, historico_erros, historico_planos, interesses") \
                        .eq("id_aluno", id_aluno) \
                        .maybe_single().execute()
                except Exception as e_busca:
                    print(f"⚠️ [MEMÓRIA] Erro na busca (ignorando): {e_busca}")
                    mem_check = None
                
                # Verificação dupla de segurança
                if mem_check is not None and mem_check.data is not None:

                    # ATUALIZAR memória existente
                    mem_atual = mem_check.data
                    
                    hist_erros = mem_atual.get('historico_erros') or []
                    hist_erros.extend(erros_para_memoria)
                    hist_erros = hist_erros[-20:]
                    
                    hist_planos = mem_atual.get('historico_planos') or []
                    hist_planos.append({
                        "data": datetime.now().isoformat(),
                        "tipo": "plano_intervencao",
                        "id_avaliacao": id_avaliacao,
                        "foco": data_plan.get("foco_principal", "")[:100]
                    })
                    hist_planos = hist_planos[-10:]
                    
                    novos_interesses = mem_atual.get('interesses') or ''
                    if contexto_extra:
                        try:
                            interesses_novos = extrair_interesses(contexto_extra)
                            if interesses_novos:
                                todos = set(novos_interesses.split(', ')) if novos_interesses else set()
                                todos.update(interesses_novos.split(', '))
                                todos.discard('')
                                novos_interesses = ', '.join(todos)
                        except NameError:
                            novos_interesses = contexto_extra
                    
                    update_payload = {
                        "total_planos_gerados": (mem_atual.get('total_planos_gerados') or 0) + 1,
                        "historico_erros": hist_erros,
                        "historico_planos": hist_planos,
                        "interesses": novos_interesses
                    }
                    
                    supabase.table("memoria_alunos").update(update_payload).eq("id_aluno", id_aluno).execute()
                    print(f"✅ [MEMÓRIA] ATUALIZADA para aluno {id_aluno} (total planos: {update_payload['total_planos_gerados']})")
                    
                else:
                    # CRIAR nova memória
                    interesses_iniciais = ''
                    if contexto_extra:
                        try:
                            interesses_iniciais = extrair_interesses(contexto_extra)
                        except NameError:
                            interesses_iniciais = contexto_extra
                    
                    nova_memoria = {
                        "id_aluno": id_aluno,
                        "estilo_aprendizagem": "não identificado",
                        "interesses": interesses_iniciais,
                        "total_planos_gerados": 1,
                        "historico_erros": erros_para_memoria,
                        "historico_planos": [{
                            "data": datetime.now().isoformat(),
                            "tipo": "plano_intervencao",
                            "id_avaliacao": id_avaliacao,
                            "foco": data_plan.get("foco_principal", "")[:100]
                        }]
                    }
                    
                    supabase.table("memoria_alunos").insert(nova_memoria).execute()
                    print(f"✅ [MEMÓRIA] CRIADA para aluno {id_aluno} (primeiro plano)")
                    
            except Exception as e_mem:
                import traceback
                print(f"❌ [MEMÓRIA] Erro ao salvar: {e_mem}")
                traceback.print_exc()
                # Não interrompe - o plano já foi gerado com sucesso

            # ============================================
            # 🎯 RETORNO FINAL (AGORA SIM, DEPOIS DA MEMÓRIA!)
            # ============================================
            return jsonify({
                "sucesso": True,
                "dados": data_plan,
                "modelo": modelo_usado
            })

        except Exception as parse_err:
            print(f"❌ Erro ao processar JSON da IA: {parse_err}")
            print(f"🔍 Texto bruto completo (primeiros 800 chars): {texto_resp[:800]}")
            
            # Fallback: tenta gerar um plano genérico para não deixar o usuário na mão
            return jsonify({
                "sucesso": True,
                "dados": {
                    "foco_principal": "Plano gerado com base nos erros identificados",
                    "atividades": [
                        {
                            "titulo": "Revisão Dirigida",
                            "tipo": "pratica",
                            "enunciado": f"Revise com {nome_aluno} os seguintes tópicos onde ele teve dificuldade: {erros_texto[:200]}",
                            "gabarito_explicado": "Verifique se o aluno consegue explicar o raciocínio com suas próprias palavras."
                        },
                        {
                            "titulo": "Exercícios Complementares",
                            "tipo": "objetiva",
                            "enunciado": "Resolva 3 exercícios similares aos que errou na prova, com acompanhamento do professor.",
                            "gabarito_explicado": "Acompanhe o raciocínio passo a passo."
                        },
                        {
                            "titulo": "Autoavaliação",
                            "tipo": "reflexiva",
                            "enunciado": f"Peça para {nome_aluno} escrever em 5 linhas o que ele aprendeu sobre os tópicos onde teve dificuldade.",
                            "gabarito_explicado": "Avalie a capacidade de síntese e compreensão do aluno."
                        }
                    ]
                },
                "modelo": modelo_usado + " (fallback)"
            })

        # 🆕 ATUALIZAR MEMÓRIA DO ALUNO (Chamada Direta - 100% Confiável)
            try:
                erros_para_memoria = [{
                    "data": datetime.now().isoformat(),
                    "descritores": list(descritores_unicos),
                    "id_avaliacao": id_avaliacao
                }]
                
                # Busca memória existente
                mem_check = supabase.table("memoria_alunos").select("id, total_planos_gerados, historico_erros, historico_planos, interesses").eq("id_aluno", id_aluno).maybe_single().execute()
                
                if mem_check.data:
                    # ATUALIZAR memória existente
                    mem_atual = mem_check.data
                    
                    # Atualiza histórico de erros (mantém últimos 20)
                    hist_erros = mem_atual.get('historico_erros') or []
                    hist_erros.extend(erros_para_memoria)
                    hist_erros = hist_erros[-20:]
                    
                    # Atualiza histórico de planos (mantém últimos 10)
                    hist_planos = mem_atual.get('historico_planos') or []
                    hist_planos.append({
                        "data": datetime.now().isoformat(),
                        "tipo": "plano_intervencao",
                        "id_avaliacao": id_avaliacao,
                        "foco": data_plan.get("foco_principal", "")[:100]
                    })
                    hist_planos = hist_planos[-10:]
                    
                    # Atualiza interesses se houver contexto novo
                    novos_interesses = mem_atual.get('interesses') or ''
                    if contexto_extra:
                        interesses_novos = extrair_interesses(contexto_extra)
                        if interesses_novos:
                            todos = set(novos_interesses.split(', ')) if novos_interesses else set()
                            todos.update(interesses_novos.split(', '))
                            todos.discard('')
                            novos_interesses = ', '.join(todos)
                    
                    update_payload = {
                        "total_planos_gerados": (mem_atual.get('total_planos_gerados') or 0) + 1,
                        "historico_erros": hist_erros,
                        "historico_planos": hist_planos,
                        "interesses": novos_interesses
                    }
                    
                    supabase.table("memoria_alunos").update(update_payload).eq("id_aluno", id_aluno).execute()
                    print(f"✅ [MEMÓRIA] Atualizada para aluno {id_aluno} (total planos: {update_payload['total_planos_gerados']})")
                    
                else:
                    # CRIAR nova memória
                    nova_memoria = {
                        "id_aluno": id_aluno,
                        "estilo_aprendizagem": "não identificado",
                        "interesses": extrair_interesses(contexto_extra),
                        "total_planos_gerados": 1,
                        "historico_erros": erros_para_memoria,
                        "historico_planos": [{
                            "data": datetime.now().isoformat(),
                            "tipo": "plano_intervencao",
                            "id_avaliacao": id_avaliacao,
                            "foco": data_plan.get("foco_principal", "")[:100]
                        }]
                    }
                    
                    supabase.table("memoria_alunos").insert(nova_memoria).execute()
                    print(f"✅ [MEMÓRIA] Criada para aluno {id_aluno} (primeiro plano)")
                    
            except Exception as e_mem:
                import traceback
                print(f"❌ [MEMÓRIA] Erro ao salvar: {e_mem}")
                traceback.print_exc()
                # Não interrompe o fluxo principal - o plano já foi gerado

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

@app.route('/api/chamar_expert', methods=['POST'])
def chamar_expert():
    try:
        dados = request.get_json() or {}
        expert_type = dados.get('expert_type')
        contexto = dados.get('contexto')
        id_aluno = dados.get('id_aluno')
        
        if not expert_type or not contexto:
            return jsonify({"sucesso": False, "erro": "Tipo do expert e contexto são obrigatórios."}), 400

        expert = EXPERTS_PEDAGOGICOS.get(expert_type)
        if not expert:
            return jsonify({"sucesso": False, "erro": "Expert não encontrado."}), 400

        # Monta o prompt final
        prompt_final = f"{expert['prompt_base']}\n\nDADOS/CONTEXTO:\n{contexto}"

        payload = {
            "contents": [{"parts": [{"text": prompt_final}]}],
            "generationConfig": {"temperature": 0.7},
        }

        # 🚨 CORREÇÃO AQUI: A função retorna 2 valores (texto, modelo), não 3.
        # Nota: Se a sua função se chamar _chamar_gemini ou outra coisa, ajuste o nome abaixo.
        resposta = _gemini_chamar(payload)
        
        # Desempacotamento seguro para 2 valores
        if isinstance(resposta, tuple) and len(resposta) >= 2:
            texto_resp = resposta[0]
            modelo_usado = resposta[1]
        else:
            texto_resp = resposta
            modelo_usado = expert.get('modelo', 'gemini-2.0-flash')

        if texto_resp is None:
            return jsonify({"sucesso": False, "erro": "Falha na comunicação com a IA."}), 500

        # Tenta extrair JSON. Se falhar (porque é texto puro), usa o texto puro.
        data_result = _extrair_json_obj(texto_resp)
        
        if data_result is None:
            data_result = {"resposta_documento": texto_resp}
        
        print(f"✅ [EXPERT {expert['nome']}] Tarefa concluída!")

        return jsonify({
            "sucesso": True,
            "dados": data_result,
            "expert": expert['nome'],
            "modelo": modelo_usado
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 📝 NOVA: GERADOR DE EXERCÍCIOS PRÁTICOS INDIVIDUAIS
# ==========================================================
@app.route('/api/gerar_exercicios_individual', methods=['POST'])
def api_gerar_exercicios():
    """Gera lista de exercícios práticos baseada nos erros do aluno."""
    try:
        dados = request.get_json() or {}
        id_aluno = dados.get('id_aluno')
        id_avaliacao = dados.get('id_avaliacao')
        quantidade = int(dados.get('quantidade', 5))
        contexto_extra = dados.get('contexto_extra', '')
        
        if not id_aluno or not id_avaliacao:
            return jsonify({"sucesso": False, "erro": "ID do Aluno e Prova são obrigatórios."}), 400

        id_aluno = int(id_aluno)
        id_avaliacao = int(id_avaliacao)

        # Busca aluno
        r_aluno = supabase.table("alunos").select("nome_completo, id_turma").eq("id", id_aluno).maybe_single().execute()
        if not r_aluno.data:
            return jsonify({"sucesso": False, "erro": "Aluno não encontrado."}), 404
        
        nome_aluno = r_aluno.data.get('nome_completo', 'Aluno')
        id_turma = r_aluno.data.get('id_turma')

        # Descobre o ano
        ano_serie = 6
        if id_turma:
            r_turma = supabase.table("turmas").select("nome").eq("id", id_turma).maybe_single().execute()
            if r_turma.data:
                import re
                m = re.search(r'(\d)', r_turma.data.get('nome', ''))
                if m: ano_serie = int(m.group(1))

        # Busca erros (mesma lógica da intervenção)
        r_obj = supabase.table("respostas") \
            .select("id_questao, resposta_aluno") \
            .eq("id_aluno", id_aluno) \
            .eq("id_avaliacao", id_avaliacao) \
            .eq("correta", False) \
            .limit(5) \
            .execute()
        
        erros_detalhados = []
        
        if r_obj.data:
            for q in r_obj.data:
                det_q = supabase.table("questoes") \
                    .select("numero, descritor, habilidade, enunciado, gabarito") \
                    .eq("id", q['id_questao']) \
                    .maybe_single().execute()
                
                if det_q.data:
                    erros_detalhados.append({
                        "numero": det_q.data.get('numero'),
                        "descritor": det_q.data.get('descritor') or det_q.data.get('habilidade') or "",
                        "enunciado": det_q.data.get('enunciado') or "",
                        "gabarito": det_q.data.get('gabarito') or "",
                        "resposta_aluno": q.get('resposta_aluno') or ""
                    })

        if not erros_detalhados:
            return jsonify({
                "sucesso": True,
                "dados": {
                    "titulo": f"Exercícios de Reforço - {nome_aluno}",
                    "mensagem": "Nenhum erro crítico encontrado. O aluno está indo bem!",
                    "exercicios": []
                }
            })

        erros_texto = "\n".join([
            f"- Questão {e['numero']} ({e['descritor']}): \"{e['enunciado'][:250]}\" | Aluno respondeu: \"{e['resposta_aluno']}\" | Correto: \"{e['gabarito']}\""
            for e in erros_detalhados
        ])

        prompt = f"""
Você é um professor especialista em criar exercícios de reforço para alunos do {ano_serie}º ano.

ALUNO: {nome_aluno}
CONTEXTO DO PROFESSOR: "{contexto_extra if contexto_extra else 'nenhum'}"

ERROS QUE O ALUNO COMETEU NA PROVA:
{erros_texto}

TAREFA: Crie EXATAMENTE {quantidade} exercícios NOVOS (diferentes dos originais) para o aluno praticar os mesmos conceitos que errou.

REGRAS:
1. Cada exercício deve trabalhar UM dos erros listados.
2. Os exercícios devem ser INÉDITOS (não copie os originais).
3. Dificuldade progressiva: comece fácil e termine mais desafiador.
4. Linguagem adequada ao {ano_serie}º ano.
5. Se houver contexto do professor, use-o nos enunciados.

FORMATO (JSON puro, sem markdown):
{{
  "titulo": "Lista de Exercícios de Reforço - {nome_aluno}",
  "exercicios": [
    {{
      "numero": 1,
      "descritor_foco": "Descritor que este exercício trabalha",
      "enunciado": "Enunciado completo do exercício",
      "alternativas": {{"A": "...", "B": "...", "C": "...", "D": "..."}},
      "gabarito": "A",
      "resolucao": "Resolução passo a passo para o professor/aluno conferir"
    }}
  ]
}}

Se os erros não forem de múltipla escolha, crie exercícios dissertativos sem o campo "alternativas" e "gabarito", apenas "resposta_esperada".

COMECE COM {{ E TERMINE COM }}.
"""

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
        }

        texto_resp, modelo_usado, chave_usada = _gemini_chamar(payload)
        
        if texto_resp is None:
            return jsonify({"sucesso": False, "erro": "Falha na comunicação com a IA."}), 500

        data_exercicios = _extrair_json_obj(texto_resp)
        
        if data_exercicios is None:
            return jsonify({"sucesso": False, "erro": "IA retornou formato inválido. Tente novamente."}), 500

        print(f"✅ [EXERCÍCIOS] {len(data_exercicios.get('exercicios', []))} exercícios gerados para {nome_aluno}")

        return jsonify({
            "sucesso": True,
            "dados": data_exercicios,
            "modelo": modelo_usado
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 🚀 NOVO: GERADOR DE PLANO DE RECUPERAÇÃO DIRIGIDA
# ==========================================================
@app.route('/api/gerar_plano_recuperacao', methods=['POST'])
def gerar_plano_recuperacao():
    """Recebe as habilidades/descritores com baixo desempenho e pede à IA um plano de recuperação."""
    try:
        dados = request.get_json() or {}
        itens_ruins = dados.get('itens_ruins', [])
        tipo_analise = dados.get('tipo_analise', 'Descritor')
        ano = dados.get('ano', 6)
        componente = dados.get('componente', 'Matemática')
        quantidade = dados.get('quantidade', 3) 

        if not itens_ruins:
            return jsonify({"sucesso": False, "erro": "Nenhum item com baixo desempenho informado."}), 400

        lista_formatada = ", ".join(itens_ruins)
        
        prompt = (
            f"Você é um especialista pedagógico em {componente} para o {ano}º ano do Ensino Fundamental.\n"
            f"O professor aplicou uma prova e identificou que a turma teve desempenho CRÍTICO (menos de 50% de acerto) "
            f"nos seguintes {tipo_analise}s: {lista_formatada}.\n\n"
            f"Sua missão é criar um **PLANO DE RECUPERAÇÃO DIRIGIDA** prático e eficaz.\n"
            f"Você deve gerar EXATAMENTE {quantidade} atividades de recuperação progressivas.\n\n"
            f"Responda SOMENTE em formato JSON válido com a seguinte estrutura:\n"
            f'{{"plano": "Um parágrafo curto explicando o foco da recuperação", '
            f'"atividades": [{{"titulo": "Nome da atividade", "descricao": "Como o professor deve aplicar", "exemplo_pratico": "Um exemplo de exercício ou contexto do dia a dia"}}]}}'
        )

        payload = {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
        }

        texto, modelo, chave = _gemini_chamar(payload)
        
        if texto is None:
            return jsonify({"sucesso": False, "erro": f"Sem cota em todas as chaves: {chave}"}), 429

        try:
            texto_limpo = texto.replace("```json", "").replace("```", "").strip()
            resposta_ia = jsonlib.loads(texto_limpo)
        except Exception:
            resposta_ia = {"plano": "Recuperação focada nos itens: " + lista_formatada, "atividades": [{"titulo": "Atividade Gerada", "descricao": texto, "exemplo_pratico": "-"}]}

        print(f"🚀 [RECUPERAÇÃO] Plano de {quantidade} atividades gerado para {itens_ruins} com {modelo}")
        
        return jsonify({
            "sucesso": True,
            "plano": resposta_ia,
            "modelo": modelo
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

    # Lista de palavras-chave comuns
    keywords = ['futebol', 'música', 'games', 'videogame', 'esporte', 'dança', 
                'arte', 'ciência', 'tecnologia', 'animais', 'natureza']
    
    interesses_encontrados = []
    contexto_lower = contexto_extra.lower()
    
    for keyword in keywords:
        if keyword in contexto_lower:
            interesses_encontrados.append(keyword)
    
    return ', '.join(interesses_encontrados) if interesses_encontrados else contexto_extra

@app.route('/api/atualizar-memoria', methods=['POST'])
def atualizar_memoria_aluno():
    """
    Atualiza a memória pedagógica do aluno com novos dados
    Chamado automaticamente após gerar plano, exercício ou correção
    """
    try:
        dados = request.get_json() or {}
        
        id_aluno = dados.get('id_aluno')
        id_avaliacao = dados.get('id_avaliacao')
        tipo_evento = dados.get('tipo', 'geral')  # 'plano', 'exercicio', 'correcao'
        contexto_extra = dados.get('contexto_extra', '')
        erros_detectados = dados.get('erros', [])
        
        if not id_aluno:
            return jsonify({"sucesso": False, "erro": "ID do aluno obrigatório"}), 400
        
        # Busca memória existente ou cria nova
        memoria = supabase.table("memoria_alunos").select("*").eq("id_aluno", id_aluno).execute()
        
        if not memoria.data:
            # Criar nova memória
            nova_memoria = {
                "id_aluno": id_aluno,
                "estilo_aprendizagem": "não identificado",
                "interesses": extrair_interesses(contexto_extra),
                "total_planos_gerados": 1 if tipo_evento == 'plano' else 0,
                "historico_erros": erros_detectados,
                "historico_planos": [{
                    "data": datetime.now().isoformat(),
                    "tipo": tipo_evento,
                    "id_avaliacao": id_avaliacao
                }] if tipo_evento == 'plano' else []
            }
            
            result = supabase.table("memoria_alunos").insert(nova_memoria).execute()
            print(f"✅ [MEMÓRIA] Nova memória criada para aluno {id_aluno}")
            
        else:
            # Atualizar memória existente
            memoria_atual = memoria.data[0]
            
            # Atualizar contadores
            novo_total_planos = memoria_atual['total_planos_gerados']
            if tipo_evento == 'plano':
                novo_total_planos += 1
            
            # Atualizar histórico de erros (manter últimos 20)
            historico_erros = memoria_atual.get('historico_erros', [])
            if erros_detectados:
                historico_erros.extend(erros_detectados)
                historico_erros = historico_erros[-20:]  # Manter só os últimos 20
            
            # Atualizar histórico de planos (manter últimos 10)
            historico_planos = memoria_atual.get('historico_planos', [])
            if tipo_evento == 'plano':
                historico_planos.append({
                    "data": datetime.now().isoformat(),
                    "tipo": tipo_evento,
                    "id_avaliacao": id_avaliacao
                })
                historico_planos = historico_planos[-10:]  # Manter só os últimos 10
            
            # Atualizar interesses se houver contexto novo
            novos_interesses = memoria_atual.get('interesses', '')
            if contexto_extra:
                interesses_extraidos = extrair_interesses(contexto_extra)
                if interesses_extraidos:
                    todos_interesses = set(novos_interesses.split(', ')) if novos_interesses else set()
                    todos_interesses.update(interesses_extraidos.split(', '))
                    novos_interesses = ', '.join(todos_interesses)
            
            # Atualizar no banco
            update_data = {
                "total_planos_gerados": novo_total_planos,
                "historico_erros": historico_erros,
                "historico_planos": historico_planos,
                "interesses": novos_interesses
            }
            
            result = supabase.table("memoria_alunos").update(update_data).eq("id_aluno", id_aluno).execute()
            print(f"✅ [MEMÓRIA] Memória atualizada para aluno {id_aluno}")
        
        return jsonify({
            "sucesso": True,
            "mensagem": "Memória atualizada com sucesso"
        })
        
    except Exception as e:
        print(f"❌ Erro ao atualizar memória: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500


@app.route('/api/obter-memoria/<int:id_aluno>', methods=['GET'])
def obter_memoria_aluno(id_aluno):
    """
    Retorna a memória pedagógica completa do aluno
    Usado para personalizar planos e intervenções
    """
    try:
        memoria = supabase.table("memoria_alunos").select("*").eq("id_aluno", id_aluno).execute()
        
        if not memoria.data:
            # Retornar memória vazia (não é erro, é aluno novo)
            return jsonify({
                "sucesso": True,
                "memoria": {
                    "id_aluno": id_aluno,
                    "estilo_aprendizagem": "não identificado",
                    "interesses": "",
                    "pontos_fortes": [],
                    "total_planos_gerados": 0,
                    "historico_erros": [],
                    "historico_planos": []
                }
            })
        
        return jsonify({
            "sucesso": True,
            "memoria": memoria.data[0]
        })
        
    except Exception as e:
        print(f"❌ Erro ao obter memória: {e}")
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 📊 UPLOAD DE PLANILHA E DIAGNÓSTICO AUTOMÁTICO
# ==========================================================
import csv
import io

@app.route('/api/upload_diagnostico', methods=['POST'])
def upload_diagnostico():
    try:
        if 'file' not in request.files:
            return jsonify({"sucesso": False, "erro": "Nenhum arquivo enviado."}), 400
        
        file = request.files['file']
        if file.filename == '':
            return jsonify({"sucesso": False, "erro": "Arquivo vazio."}), 400

        # Lê o CSV
        content = file.read().decode('utf-8-sig')  # utf-8-sig remove BOM do Excel
        reader = csv.DictReader(io.StringIO(content), delimiter=',')
        
        alunos = []
        total_acertos_por_questao = {}
        total_alunos = 0
        soma_notas = 0
        niveis_count = {"Abaixo do Básico": 0, "Básico": 0, "Adequado": 0, "Avançado": 0}
        
        for row in reader:
            # Pula linhas vazias ou cabeçalhos de estatísticas
            if not row.get('Aluno') or not row.get('Aluno').strip():
                continue
            if row.get('Aluno').strip() in ['Total de Alunos', 'Abaixo do Básico', 'Questão com mais acertos']:
                continue
                
            total_alunos += 1
            
            # Nota final (tenta converter, tratando vírgula como decimal)
            nota_str = row.get('Nota Final', '0').replace(',', '.')
            try:
                nota = float(nota_str)
            except:
                nota = 0.0
            soma_notas += nota
            
            # Nível SAEB
            nivel = row.get('Nível SAEB', '').strip()
            if 'Abaixo' in nivel:
                niveis_count["Abaixo do Básico"] += 1
            elif 'Básico' in nivel:
                niveis_count["Básico"] += 1
            elif 'Adequado' in nivel:
                niveis_count["Adequado"] += 1
            elif 'Avançado' in nivel:
                niveis_count["Avançado"] += 1
            
            # Acertos por questão (C1 a C10)
            for i in range(1, 11):
                col = f'C{i}'
                val = row.get(col, '0').strip()
                if val == '1':
                    total_acertos_por_questao[f'Q{i}'] = total_acertos_por_questao.get(f'Q{i}', 0) + 1
            
            alunos.append({
                "nome": row.get('Aluno', ''),
                "nota": nota,
                "nivel": nivel,
                "devolutiva": row.get('Devolutiva', '')
            })
        
        if total_alunos == 0:
            return jsonify({"sucesso": False, "erro": "Nenhum aluno encontrado na planilha."}), 400
        
        media_turma = round(soma_notas / total_alunos, 2)
        
        # Calcula % de acerto por questão
        percentuais_questoes = {}
        for q, acertos in total_acertos_por_questao.items():
            percentuais_questoes[q] = round((acertos / total_alunos) * 100, 1)
        
        # Identifica questão mais fácil e mais difícil
        q_mais_facil = max(percentuais_questoes, key=percentuais_questoes.get) if percentuais_questoes else "N/A"
        q_mais_dificil = min(percentuais_questoes, key=percentuais_questoes.get) if percentuais_questoes else "N/A"
        
        # Monta contexto para a IA
        contexto_ia = f"""
TURMA: {total_alunos} alunos
MÉDIA GERAL: {media_turma}
DISTRIBUIÇÃO POR NÍVEL SAEB:
- Abaixo do Básico: {niveis_count['Abaixo do Básico']} alunos ({round(niveis_count['Abaixo do Básico']/total_alunos*100)}%)
- Básico: {niveis_count['Básico']} alunos ({round(niveis_count['Básico']/total_alunos*100)}%)
- Adequado: {niveis_count['Adequado']} alunos ({round(niveis_count['Adequado']/total_alunos*100)}%)
- Avançado: {niveis_count['Avançado']} alunos ({round(niveis_count['Avançado']/total_alunos*100)}%)

QUESTÃO COM MAIS ACERTOS: {q_mais_facil} ({percentuais_questoes.get(q_mais_facil, 0)}% de acerto)
QUESTÃO COM MENOS ACERTOS: {q_mais_dificil} ({percentuais_questoes.get(q_mais_dificil, 0)}% de acerto)

PERCENTUAL DE ACERTO POR QUESTÃO:
{chr(10).join([f'{q}: {p}%' for q, p in sorted(percentuais_questoes.items())])}
"""
        
        # Chama o Expert Analista de Desempenho
        expert = EXPERTS_PEDAGOGICOS.get('analista_desempenho')
        prompt_final = f"{expert['prompt_base']}\n\nDADOS/CONTEXTO:\n{contexto_ia}"
        
        payload = {
            "contents": [{"parts": [{"text": prompt_final}]}],
            "generationConfig": {"temperature": 0.7},
        }
        
        resposta = _gemini_chamar(payload)
        if isinstance(resposta, tuple) and len(resposta) >= 2:
            texto_ia = resposta[0]
            modelo = resposta[1]
        else:
            texto_ia = str(resposta) if resposta else "Falha ao gerar diagnóstico."
            modelo = "gemini-2.0-flash"
        
        # Tenta extrair JSON, se falhar usa texto puro
        data_result = _extrair_json_obj(texto_ia)
        if data_result is None:
            data_result = {"resposta_documento": texto_ia}
        
        return jsonify({
            "sucesso": True,
            "estatisticas": {
                "total_alunos": total_alunos,
                "media_turma": media_turma,
                "niveis": niveis_count,
                "percentuais_questoes": percentuais_questoes,
                "q_mais_facil": q_mais_facil,
                "q_mais_dificil": q_mais_dificil
            },
            "diagnostico_ia": data_result,
            "alunos_resumo": alunos[:5]  # Só os 5 primeiros para não pesar
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 🧮 MOTOR DE CLASSIFICAÇÃO AUTOMÁTICA (COM FILTRO DE TURMA)
# ==========================================================
@app.route('/api/classificar_prova/<int:id_avaliacao>', methods=['POST'])
def classificar_prova(id_avaliacao):
    try:
        # 1. Recebe o filtro de turma enviado pelo site
        dados_recebidos = request.get_json() or {}
        id_turma_filtro = dados_recebidos.get('id_turma')
        print(f"🔍 DEBUG: Prova {id_avaliacao} | Filtro de Turma: {id_turma_filtro}")

        # 2. Monta a consulta para buscar os ALUNOS
        query_alunos = supabase.table('alunos').select('id, nome_completo, id_turma')

        # Se uma turma foi selecionada, aplica o filtro AGORA (no banco de dados)
        if id_turma_filtro:
            query_alunos = query_alunos.eq('id_turma', int(id_turma_filtro))

        response_alunos = query_alunos.execute()
        alunos_lista = response_alunos.data

        # 3. Organiza os alunos e corrige o nome para o site
        alunos_dict = {}
        for a in alunos_lista:
            # O site espera 'nome', então copiamos o 'nome_completo' para 'nome'
            a['nome'] = a.get('nome_completo', 'Aluno Desconhecido')
            alunos_dict[a['id']] = a

        if not alunos_dict:
            return jsonify({"sucesso": True, "alunos": [], "msg": "Nenhum aluno encontrado nesta turma."})

        # 4. Busca as RESPOSTAS apenas dos alunos dessa turma (muito mais rápido!)
        ids_validos = list(alunos_dict.keys())
        
        respostas_resp = supabase.table('respostas').select('*')\
            .eq('id_avaliacao', id_avaliacao)\
            .in_('id_aluno', ids_validos)\
            .execute()
        
        respostas = respostas_resp.data

        # 5. Agrupar respostas por aluno
        respostas_por_aluno = {}
        for resp in respostas:
            id_aluno = resp['id_aluno']
            if id_aluno not in respostas_por_aluno:
                respostas_por_aluno[id_aluno] = []
            respostas_por_aluno[id_aluno].append(resp)

        # 6. Processar cada aluno (calcular nota e classificar)
        alunos_processados = []
        for id_aluno, lista_respostas in respostas_por_aluno.items():
            aluno_info = alunos_dict.get(id_aluno)
            if not aluno_info:
                continue

            # Calcular nota (soma de acertos / total de questões * 10)
            total_questoes = len(lista_respostas)
            acertos = sum(1 for r in lista_respostas if r.get('correta') == True or r.get('acertou') == True)
            
            if total_questoes > 0:
                nota_final = round((acertos / total_questoes) * 10, 1)
            else:
                nota_final = 0.0

            # Classificar por nível SAEB (sua régua pedagógica)
            if nota_final >= 7.5:
                nivel_saeb = 'Avançado'
            elif nota_final >= 5.0:
                nivel_saeb = 'Adequado'
            elif nota_final >= 2.5:
                nivel_saeb = 'Básico'
            else:
                nivel_saeb = 'Abaixo do Básico'

            alunos_processados.append({
                'id': id_aluno,
                'nome': aluno_info['nome'],
                'id_turma': aluno_info.get('id_turma'),
                'nota_final': nota_final,
                'acertos': acertos,
                'total_questoes': total_questoes,
                'nivel_saeb': nivel_saeb
            })

        # 7. Retornar os dados para o site
        return jsonify({
            "sucesso": True,
            "alunos": alunos_processados,
            "total_alunos": len(alunos_processados),
            "turma_filtrada": id_turma_filtro
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 🏫 LISTAR TURMAS (COM FILTRO DE SEGURANÇA POR PROFESSOR)
# ==========================================================
@app.route('/api/listar_turmas', methods=['GET'])
def listar_turmas():
    try:
        # 1. Pega o ID do usuário logado que veio do site
        user_id = request.args.get('user_id')
        
        if not user_id:
            return jsonify({"sucesso": False, "erro": "Usuário não identificado"}), 401

        # 2. Busca o perfil do usuário no Supabase para ver seu tipo e suas turmas
        # Nota: O Supabase usa 'id' na tabela perfis para ligar com o usuário autenticado
        perfil_resp = supabase.table('perfis').select('tipo_usuario, turmas_id').eq('id', user_id).single().execute()
        
        if not perfil_resp.data:
            return jsonify({"sucesso": False, "erro": "Perfil não encontrado no banco"}), 404

        perfil = perfil_resp.data
        tipo_usuario = perfil.get('tipo_usuario')
        turmas_id = perfil.get('turmas_id')

        # 3. Monta a consulta para buscar as turmas
        query_turmas = supabase.table('turmas').select('id, nome, serie').order('nome')

        # 4. Aplica o filtro de segurança
        if tipo_usuario == 'professor':
            if isinstance(turmas_id, list):
                # Se o professor tiver várias turmas (array no banco)
                query_turmas = query_turmas.in_('id', turmas_id)
            elif turmas_id:
                # Se o professor tiver apenas uma turma (ID único)
                query_turmas = query_turmas.eq('id', turmas_id)
            else:
                # Professor sem turma vinculada
                return jsonify({"sucesso": True, "turmas": [], "msg": "Nenhuma turma vinculada ao seu perfil."})
        
        # Se for 'coordenador' ou 'admin', a query roda sem filtro (mostra todas)

        response = query_turmas.execute()
        turmas = response.data if response.data else []
        
        return jsonify({"sucesso": True, "turmas": turmas})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 📋 LISTAR AVALIAÇÕES
# ==========================================================
@app.route('/api/listar_avaliacoes', methods=['GET'])
def listar_avaliacoes():
    try:
        response = supabase.table('avaliacoes').select('id, nome').order('id', desc=True).execute()
        avaliacoes = response.data if response.data else []
        return jsonify({"sucesso": True, "avaliacoes": avaliacoes})
    except Exception as e:
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 🚀 ROTA PRINCIPAL: PROCESSAR IMAGEM OMR (Integração com services/omr.py)
# ==========================================================
@app.route('/api/processar_imagem_omr', methods=['POST'])
def processar_imagem_omr():
    """Recebe imagem base64, chama o serviço OMR profissional e retorna o resultado"""
    try:
        if not request.is_json:
            return jsonify({"sucesso": False, "erro": "Formato inválido. Envie JSON."}), 400
        
        dados = request.get_json()
        imagem_base64 = dados.get('imagem')
        id_aluno = dados.get('id_aluno')
        id_avaliacao = dados.get('id_avaliacao')

        if not imagem_base64 or not id_aluno or not id_avaliacao:
            return jsonify({"sucesso": False, "erro": "Dados incompletos"}), 400

        # 1. Buscar gabarito oficial no Supabase
        questoes = supabase.table('questoes') \
            .select('numero, gabarito') \
            .eq('id_avaliacao', id_avaliacao) \
            .order('numero') \
            .execute()
        
        if not questoes.data:
            return jsonify({"sucesso": False, "erro": "Prova sem questões cadastradas"}), 404
        
        gabarito_oficial = [q['gabarito'].upper() for q in questoes.data]
        total_questoes = len(gabarito_oficial)
        print(f"📋 Gabarito oficial carregado: {total_questoes} questões")

        # 2. Decodificar e salvar imagem temporária
        if ',' in imagem_base64:
            imagem_base64 = imagem_base64.split(',')[1]
        img_bytes = base64.b64decode(imagem_base64)
        
        upload_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
        if not os.path.exists(upload_dir):
            os.makedirs(upload_dir)
        
        temp_path = os.path.join(upload_dir, f'temp_{id_aluno}_{id_avaliacao}.jpg')
        with open(temp_path, 'wb') as f:
            f.write(img_bytes)

        # 3. 🔥 CHAMAR O SERVIÇO OMR PROFISSIONAL
        from services.omr import processar_imagem
        respostas_lidas = processar_imagem(temp_path, gabarito_oficial)
        print(f"✅ Respostas lidas pelo OMR: {respostas_lidas}")

        # 4. Comparar respostas e calcular nota
        detalhes_respostas = []
        acertos = 0
        
        for i, gabarito in enumerate(gabarito_oficial):
            num_questao = i + 1
            resposta_aluno = respostas_lidas[i] if i < len(respostas_lidas) else ''
            correta = (resposta_aluno == gabarito)
            if correta:
                acertos += 1
            
            detalhes_respostas.append({
                "questao": num_questao,
                "resposta": resposta_aluno,
                "correta": correta,
                "gabarito": gabarito
            })

        nota_final = (acertos / total_questoes) * 10 if total_questoes > 0 else 0

        # 5. Buscar nomes
        nome_aluno = f"Aluno ID {id_aluno}"
        nome_prova = f"Prova ID {id_avaliacao}"
        try:
            resp_aluno = supabase.table("alunos").select("nome_completo").eq("id", id_aluno).execute()
            if resp_aluno.data:
                nome_aluno = resp_aluno.data[0]['nome_completo']
            
            resp_prova = supabase.table("avaliacoes").select("nome").eq("id", id_avaliacao).execute()
            if resp_prova.data:
                nome_prova = resp_prova.data[0]['nome']
        except Exception as e:
            print(f"⚠️ Erro ao buscar nomes: {e}")

        # 6. Ler a imagem de debug gerada pelo omr.py
        img_debug_path = os.path.join(upload_dir, 'debug_leitura_final.jpg')
        img_base64_debug = ""
        if os.path.exists(img_debug_path):
            with open(img_debug_path, 'rb') as f:
                img_base64_debug = f"data:image/jpeg;base64,{base64.b64encode(f.read()).decode('utf-8')}"

        # 7. Limpar arquivo temporário
        try:
            os.remove(temp_path)
        except:
            pass

        return jsonify({
            "sucesso": True,
            "nome_aluno": nome_aluno,
            "nome_prova": nome_prova,
            "nota_final": round(nota_final, 1),
            "acertos": acertos,
            "total_questoes": total_questoes,
            "detalhes_respostas": detalhes_respostas,
            "imagem_processada": img_base64_debug
        }), 200

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500
    
    
# ==========================================================
# 🚀 ROTA IMAGEM PARA CORETOR DISERTATIVA HTML
# ==========================================================

#import cv2
import numpy as np
#from pyzbar import pyzbar

@app.route('/api/corrigir_por_foto_qr', methods=['POST'])
def corrigir_por_foto_qr():
    try:
        data = request.json
        
        fotos = data.get('fotos')
        id_aluno = data.get('id_aluno')
        id_prova = data.get('id_prova')
        
        print(f" Recebido: id_aluno={id_aluno}, id_prova={id_prova}, fotos={len(fotos) if fotos else 0}")
        
        if not fotos or not id_aluno or not id_prova:
            return jsonify({"sucesso": False, "erro": "Dados incompletos"}), 400
        
        # Busca dados da prova
        prova = supabase_admin.table('avaliacoes') \
            .select('nome, numero_questoes') \
            .eq('id', id_prova) \
            .execute()
        
        # Busca dados do aluno
        aluno = supabase_admin.table('alunos') \
            .select('nome_completo') \
            .eq('id', id_aluno) \
            .execute()
        
        if not prova.data or not aluno.data:
            return jsonify({"sucesso": False, "erro": "Prova ou aluno não encontrado"}), 404
        
        nome_prova = prova.data[0]['nome']
        nome_aluno = aluno.data[0]['nome_completo']
        total_questoes = prova.data[0]['numero_questoes']
        
        print(f"✅ Prova: {nome_prova}, Aluno: {nome_aluno}, Questões: {total_questoes}")
        
        # Busca critérios de correção da tabela questoes_abertas
        questoes = supabase_admin.table('questoes_abertas') \
            .select('numero, enunciado, resposta_esperada, valor, habilidade_codigo, descritor_codigo') \
            .eq('id_avaliacao', id_prova) \
            .order('numero') \
            .execute()
        
        print(f" Questões encontradas: {len(questoes.data) if questoes.data else 0}")
        
        criterios = []
        valor_total = 0.0  # ← SEMPRE DEFINIDO NO INÍCIO
        
        if questoes.data:
            for q in questoes.data:
                try:
                    valor_questao = float(q.get('valor', 0))
                except (ValueError, TypeError):
                    valor_questao = 0.0
                
                valor_total += valor_questao
                
                criterios.append({
                    "numero": q.get('numero', 0),
                    "enunciado": q.get('enunciado', ''),
                    "criterios_correcao": q.get('resposta_esperada', ''),
                    "valor": valor_questao,
                    "habilidade_codigo": q.get('habilidade_codigo', ''),
                    "descritor_codigo": q.get('descritor_codigo', '')
                })
        
        print(f" Valor total da prova: {valor_total}")
        print(f"📝 Critérios montados: {len(criterios)}")
        
        return jsonify({
            "sucesso": True,
            "id_aluno": id_aluno,
            "id_prova": id_prova,
            "nome_aluno": nome_aluno,
            "nome_prova": nome_prova,
            "total_questoes": total_questoes,
            "valor_total_prova": round(valor_total, 2),
            "criterios": criterios,
            "total_fotos": len(fotos)
        })
        
    except Exception as e:
        import traceback
        erro_detalhe = traceback.format_exc()
        print(f"❌ ERRO EM corrigir_por_foto_qr: {erro_detalhe}")
        return jsonify({"sucesso": False, "erro": str(e)}), 500


# Nova rota para salvar a correção final após aprovação do professor
@app.route('/api/salvar_correcao', methods=['POST'])
def salvar_correcao():
    try:
        from datetime import datetime
        import json
        
        data = request.json
        
        id_aluno = data.get('id_aluno')
        id_prova = data.get('id_prova')
        notas_questoes = data.get('notas_questoes', [])
        nota_final = float(data.get('nota_final', 0.0))
        nivel_saeb = data.get('nivel_saeb', 'Não classificado')
        
        if not id_aluno or not id_prova:
            return jsonify({"sucesso": False, "erro": "Dados incompletos"}), 400
        
        # Monta a devolutiva
        resumo_devolutiva = "Correção Assistida por IA:\n\n"
        for q in notas_questoes:
            num = q.get('numero', '?')
            nota = q.get('nota', 0)
            valor_max = q.get('valor_maximo', '?')
            coment = q.get('comentario', 'Sem comentário')
            resumo_devolutiva += f"Questão {num}: {nota}/{valor_max} pts\nComentário: {coment}\n---\n"
        
        print(f"💾 Salvando resultado: Aluno {id_aluno}, Avaliação {id_prova}, Nota {nota_final}")
        
        # 1. DELETAR O REGISTRO ANTIGO (se existir)
        # Isso evita o erro de "duplicate key"
        supabase_admin.table('resultados').delete() \
            .eq('id_aluno', id_aluno) \
            .eq('id_avaliacao', id_prova) \
            .execute()
        
        # 2. INSERIR O NOVO REGISTRO
        resultado = supabase_admin.table('resultados').insert({
            'id_aluno': id_aluno,
            'id_avaliacao': id_prova,
            'nota_bruta': nota_final,
            'nota_final': round(nota_final, 1),
            'nivel_saeb': nivel_saeb,
            'devolutiva': resumo_devolutiva,
            'data_correcao': datetime.now().isoformat()
        }).execute()
        
        return jsonify({
            "sucesso": True,
            "id_resultado": resultado.data[0]['id'] if resultado.data else None
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ========================================================================
# 👤 ROTA: Buscar dados completos do aluno (com turma)
# ========================================================================
@app.route('/api/dados_aluno/<int:id_aluno>', methods=['GET'])
def dados_aluno(id_aluno):
    try:
        # 1. Busca o aluno na tabela 'alunos'
        aluno = supabase_admin.table('alunos') \
            .select('id, nome_completo, numero_chamada, id_turma') \
            .eq('id', id_aluno) \
            .execute()
        
        if not aluno.data:
            return jsonify({
                "sucesso": False, 
                "erro": f"Aluno {id_aluno} não encontrado"
            }), 404
        
        aluno_info = aluno.data[0]
        
        # 2. Busca o nome da turma na tabela 'turmas'
        nome_turma = "Turma não encontrada"
        if aluno_info.get('id_turma'):
            turma = supabase_admin.table('turmas') \
                .select('nome') \
                .eq('id', aluno_info['id_turma']) \
                .execute()
            if turma.data and len(turma.data) > 0:
                nome_turma = turma.data[0]['nome']
        
        return jsonify({
            "sucesso": True,
            "nome_completo": aluno_info['nome_completo'],
            "numero_chamada": aluno_info['numero_chamada'],
            "nome_turma": nome_turma,
            "id_aluno": id_aluno
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({
            "sucesso": False, 
            "erro": f"Erro ao buscar dados do aluno: {str(e)}"
        }), 500


        # ========================================================================
# 📊 ROTA: EXPORTAR PLANILHA COM RESULTADOS DA TURMA (CSV)
# ========================================================================
@app.route('/api/exportar_planilha', methods=['GET'])
def exportar_planilha():
    try:
        id_turma = request.args.get('id_turma')
        id_avaliacao = request.args.get('id_avaliacao')
        
        if not id_turma or not id_avaliacao:
            return jsonify({"sucesso": False, "erro": "Informe turma e avaliação"}), 400
        
        import csv
        import io
        from datetime import datetime
        
        alunos_resp = supabase.table("alunos").select("id, nome_completo, numero_chamada").eq("id_turma", int(id_turma)).order("numero_chamada").execute()
        alunos = alunos_resp.data or []
        
        resultados_resp = supabase.table("resultados").select("id_aluno, nota_bruta, nota_final, nivel_saeb").eq("id_avaliacao", int(id_avaliacao)).execute()
        resultados = {r['id_aluno']: r for r in (resultados_resp.data or [])}
        
        turma_resp = supabase.table("turmas").select("nome").eq("id", int(id_turma)).maybe_single().execute()
        av_resp = supabase.table("avaliacoes").select("nome").eq("id", int(id_avaliacao)).maybe_single().execute()
        
        nome_turma = turma_resp.data.get('nome', 'Turma') if turma_resp.data else 'Turma'
        nome_avaliacao = av_resp.data.get('nome', 'Avaliação') if av_resp.data else 'Avaliação'
        
        output = io.StringIO()
        writer = csv.writer(output, delimiter=';', quoting=csv.QUOTE_NONNUMERIC)
        
        writer.writerow([f"Turma: {nome_turma}"])
        writer.writerow([f"Avaliação: {nome_avaliacao}"])
        writer.writerow([f"Data: {datetime.now().strftime('%d/%m/%Y %H:%M')}"])
        writer.writerow([])
        writer.writerow(["Nº Chamada", "Nome do Aluno", "Nota Bruta", "Nota Final", "Nível SAEB"])
        
        for aluno in alunos:
            res = resultados.get(aluno['id'])
            nota_bruta = round(float(res['nota_bruta']), 2) if res and res.get('nota_bruta') is not None else '-'
            nota_final = round(float(res['nota_final']), 1) if res and res.get('nota_final') is not None else '-'
            nivel = res.get('nivel_saeb', '-') if res else '-'
            
            writer.writerow([aluno.get('numero_chamada', '-'), aluno.get('nome_completo', 'Sem nome'), nota_bruta, nota_final, nivel])
        
        output.seek(0)
        nome_arquivo = f"resultados_{nome_turma}_{nome_avaliacao}.csv"
        
        response = send_file(io.BytesIO(output.getvalue().encode('utf-8-sig')), mimetype='text/csv', as_attachment=True, download_name=nome_arquivo)
        response.headers['Cache-Control'] = 'no-store'
        return response
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ========================================================================
# 🤖 ROTA PARA GERAÇÃO DE IA (USANDO GROQ - MODELO DISPONÍVEL)
# ========================================================================
@app.route('/api/ia_geral', methods=['POST', 'OPTIONS'])
def ia_geral():
    # 1. Responder ao preflight do CORS
    if request.method == 'OPTIONS':
        return '', 204
        
    try:
        data = request.json
        prompt = data.get('prompt', '')
        
        if not prompt:
            return jsonify({'sucesso': False, 'erro': 'Prompt não fornecido'}), 400
            
        print(f"🤖 [IA_GERAL] Recebido prompt com {len(prompt)} caracteres")
        
        # 2. Pega a chave da Groq do Render
        import os
        groq_key = os.environ.get('GROQ_API_KEY')
        if not groq_key:
            print("❌ [IA_GERAL] Chave GROQ_API_KEY não configurada no Render!")
            return jsonify({
                'sucesso': False, 
                'erro': 'Chave da IA não configurada no servidor. Contate o administrador.'
            }), 500
        
        print(f"🔑 [IA_GERAL] Chave Groq encontrada: {groq_key[:10]}...")
        
        # 3. Chama a Groq
        from openai import OpenAI
        import os
        groq_key = os.environ.get('GROQ_API_KEY') or os.environ.get('GROQ_KEY')
        client = OpenAI(
            api_key=groq_key,
            base_url="https://api.groq.com/openai/v1"
        )
        
        # 🚨 MODELO DISPONÍVEL NA SUA CONTA (conforme testamos):
        modelo = 'qwen/qwen3.8-27b'
        print(f"🚀 [IA_GERAL] Chamando Groq com modelo {modelo}...")
        
        chat_completion = client.chat.completions.create(
            messages=[
                {
                    "role": "system",
                    "content": "Você é um professor especialista em educação brasileira, com profundo conhecimento da BNCC, Currículo Paulista e descritores SAEB. Responda sempre em português do Brasil, com linguagem clara e didática."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            model=modelo,
            temperature=0.7,
            max_tokens=4000,
        )
        
        texto_final = chat_completion.choices[0].message.content
        print(f"✅ [IA_GERAL] Sucesso! Resposta com {len(texto_final)} caracteres")
        
        return jsonify({
            'sucesso': True, 
            'texto': texto_final
        })
        
    except Exception as e:
        import traceback
        erro_detalhado = traceback.format_exc()
        print(f"❌ [IA_GERAL] ERRO DETALHADO:\n{erro_detalhado}")
        
        erro_str = str(e).lower()
        if 'rate_limit' in erro_str or '429' in erro_str:
            return jsonify({
                'sucesso': False, 
                'erro': '⏰ Limite de requisições atingido. Aguarde alguns segundos e tente novamente.'
            }), 429
        
        if 'api_key' in erro_str or 'authentication' in erro_str or '401' in erro_str:
            return jsonify({
                'sucesso': False, 
                'erro': '🔑 Chave da API inválida. Contate o administrador.'
            }), 401
        
        return jsonify({
            'sucesso': False, 
            'erro': f'Erro interno: {str(e)[:200]}'
        }), 500

        # ========================================================================
# 📊 NOVA: MATRIZ DE RESPOSTAS (PARA COPIAR E COLAR NA PLANILHA)
# ========================================================================
@app.route('/api/matriz_respostas/<int:id_avaliacao>', methods=['POST', 'OPTIONS'])
def matriz_respostas(id_avaliacao):
    """Retorna tabela com TODAS as respostas de TODOS os alunos, questão por questão."""
    # Responde ao preflight do CORS imediatamente
    if request.method == 'OPTIONS':
        return '', 204
        
    try:
        # 1. Recebe o filtro de turma
        dados_recebidos = request.get_json() or {}
        id_turma_filtro = dados_recebidos.get('id_turma')
        
        print(f"🔍 Matriz de respostas - Prova {id_avaliacao} | Turma: {id_turma_filtro}")
        
        # 2. Buscar alunos da turma (ou todos se não houver filtro)
        query_alunos = supabase.table('alunos').select('id, nome_completo, numero_chamada, id_turma')
        if id_turma_filtro:
            query_alunos = query_alunos.eq('id_turma', int(id_turma_filtro))
        query_alunos = query_alunos.order('numero_chamada')
        response_alunos = query_alunos.execute()
        alunos = response_alunos.data or []
        
        if not alunos:
            return jsonify({"sucesso": False, "erro": "Nenhum aluno encontrado nesta turma"}), 404
        
        # 3. Buscar gabarito oficial (para saber quantas questões tem e a ordem)
        questoes_resp = supabase.table('questoes') \
            .select('id, numero, gabarito') \
            .eq('id_avaliacao', id_avaliacao) \
            .order('numero') \
            .execute()
        questoes = questoes_resp.data or []
        total_questoes = len(questoes)
        
        # Mapeia id_questao -> numero da questão
        questoes_map = {q['id']: q['numero'] for q in questoes}
        gabarito_oficial = {q['numero']: q['gabarito'] for q in questoes}
        
        # 4. Buscar TODAS as respostas de TODOS os alunos desta prova
        ids_alunos = [a['id'] for a in alunos]
        respostas_resp = supabase.table('respostas') \
            .select('id_aluno, id_questao, resposta_aluno, correta') \
            .eq('id_avaliacao', id_avaliacao) \
            .in_('id_aluno', ids_alunos) \
            .execute()
        todas_respostas = respostas_resp.data or []
        
        # 5. Organizar dados: {id_aluno: {numero_questao: {resposta, correta}}}
        respostas_por_aluno = {}
        for resp in todas_respostas:
            id_aluno = resp['id_aluno']
            if id_aluno not in respostas_por_aluno:
                respostas_por_aluno[id_aluno] = {}
            
            num_questao = questoes_map.get(resp.get('id_questao'))
            if num_questao:
                respostas_por_aluno[id_aluno][num_questao] = {
                    'resposta': resp.get('resposta_aluno', ''),
                    'correta': resp.get('correta', False)
                }
        
        # 6. Montar a matriz final para o frontend
        matriz = []
        for aluno in alunos:
            linha = {
                'numero_chamada': aluno.get('numero_chamada', '-'),
                'nome': aluno.get('nome_completo', 'Sem nome'),
                'id_aluno': aluno.get('id'),
                'respostas': []
            }
            
            # Para cada questão, pega a resposta do aluno
            for num in range(1, total_questoes + 1):
                resp_dados = respostas_por_aluno.get(aluno['id'], {}).get(num, {})
                linha['respostas'].append({
                    'questao': num,
                    'resposta': resp_dados.get('resposta', '-'),
                    'correta': resp_dados.get('correta', False),
                    'gabarito': gabarito_oficial.get(num, '-')
                })
            
            matriz.append(linha)
        
        print(f"✅ Matriz gerada com sucesso: {len(matriz)} alunos × {total_questoes} questões")
        
        return jsonify({
            "sucesso": True,
            "matriz": matriz,
            "total_alunos": len(matriz),
            "total_questoes": total_questoes,
            "gabarito": gabarito_oficial
        })
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 🧩 MÓDULO DE INCLUSÃO: GERAR ATIVIDADE ADAPTADA (TEA/TDAH)
# Usa Groq (mesma IA do resto do sistema) ou Gemini se houver chaves
# ==========================================================
@app.route('/api/gerar_adaptacao', methods=['POST', 'OPTIONS'])
def gerar_adaptacao():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        dados = request.get_json() or {}
        perfil = dados.get('perfil') or {}
        atividade_original = (dados.get('atividade_original') or '').strip()
        contexto = dados.get('contexto') or {}

        if not perfil:
            return jsonify({"sucesso": False, "erro": "Perfil do aluno não enviado"}), 400
        if not atividade_original:
            return jsonify({"sucesso": False, "erro": "Cole a atividade original"}), 400

        tipo_nee = perfil.get('tipo_nee', 'TEA')
        nivel = perfil.get('nivel_suporte', 3)
        prefs = ", ".join(perfil.get('estrategias_preferenciais') or []) or "não informadas"
        evitar = ", ".join(perfil.get('estrategias_evitar') or []) or "não informadas"
        tempo_extra = perfil.get('tempo_adicional_minutos', 10)
        obs = perfil.get('observacoes_geral') or "nenhuma"

        regras_tea = (
            "REGRAS PARA TEA:\n"
            "- Linguagem literal e direta (sem metáforas, ironias ou duplo sentido).\n"
            "- Frases curtas (máximo 15 palavras por frase).\n"
            "- Divida cada questão em no máximo 3 passos numerados.\n"
            "- Dê previsibilidade: informe no início quantas questões são.\n"
            "- Inclua um exemplo resolvido antes da primeira questão.\n"
            "- Sugira apoio visual concreto (descreva a imagem em 'imagem_sugerida').\n"
        )
        regras_tdah = (
            "REGRAS PARA TDAH:\n"
            "- Questões curtas (no máximo 3 linhas de enunciado).\n"
            "- Destaque o comando principal em LETRAS MAIÚSCULAS.\n"
            "- Varie o formato (múltipla escolha, verdadeiro/falso, completar).\n"
            "- Inclua mensagens de incentivo a cada 3 questões (checkpoints).\n"
            "- Evite blocos longos de texto; use listas.\n"
        )
        if tipo_nee == 'TEA_TDAH':
            regras = regras_tea + "\n" + regras_tdah
        elif tipo_nee == 'TDAH':
            regras = regras_tdah
        else:
            regras = regras_tea

        formato = (
            '{"titulo":"...","instrucoes_gerais":"...",'
            '"exemplo_resolvido":{"enunciado":"...","resposta":"..."},'
            '"questoes":[{"numero":1,"enunciado":"...","passos":["passo 1","passo 2"],'
            '"alternativas":["A) ...","B) ...","C) ...","D) ..."],'
            '"resposta_correta":"A","imagem_sugerida":"descrição da imagem","dica_visual":"..."}],'
            '"tempo_sugerido_minutos":30,"estrategias_aplicadas":["..."]}'
        )

        prompt = (
            f"Você é um especialista em educação inclusiva brasileira (TEA e TDAH), "
            f"com domínio da BNCC e dos descritores SAEB.\n\n"
            f"PERFIL DO ALUNO:\n"
            f"- NEE: {tipo_nee} | Nível de suporte: {nivel} (escala 1 a 5)\n"
            f"- Estratégias que funcionam: {prefs}\n"
            f"- Estratégias a evitar: {evitar}\n"
            f"- Tempo adicional: {tempo_extra} minutos\n"
            f"- Observações do professor: {obs}\n\n"
            f"CONTEXTO DA AULA:\n"
            f"- Disciplina: {contexto.get('disciplina', 'Matemática')}\n"
            f"- Ano/Série: {contexto.get('ano', 'não informado')}\n"
            f"- Tema: {contexto.get('tema', 'não informado')}\n"
            f"- Habilidade/Descritor: {contexto.get('habilidade', 'não informado')}\n\n"
            f"ATIVIDADE ORIGINAL:\n{atividade_original}\n\n"
            f"TAREFA: Reescreva a atividade adaptada para este aluno.\n"
            f"IMPORTANTE: MANTENHA o mesmo objetivo de aprendizagem e o mesmo conteúdo. "
            f"Adapte a FORMA (linguagem, estrutura, apoios), não o conteúdo. Não infantilize.\n\n"
            f"{regras}\n"
            f"Responda SOMENTE um JSON válido neste formato exato:\n{formato}"
        )

        texto = None
        modelo_usado = None

        # 1) Tenta Gemini SOMENTE se houver chaves configuradas
        if GEMINI_CHAVES:
            try:
                payload = {
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.4, "responseMimeType": "application/json"},
                }
                texto, modelo_usado, _chave = _gemini_chamar(payload)
            except Exception as e_g:
                print(f"⚠️ [INCLUSÃO] Gemini falhou, usando Groq: {e_g}")
                texto = None

        # 2) Usa a Groq (mesma chave e modelo do /api/ia_geral que já funciona)
        if not texto:
            groq_key = os.environ.get('GROQ_API_KEY')
            if not groq_key:
                return jsonify({
                    "sucesso": False,
                    "erro": "Nenhuma IA configurada: defina GROQ_API_KEY no Render."
                }), 500
            client = OpenAI(api_key=groq_key, base_url="https://api.groq.com/openai/v1")
            chat = client.chat.completions.create(
                messages=[
                    {"role": "system", "content": "Você é um especialista em educação inclusiva brasileira (TEA e TDAH). Responda SOMENTE com JSON válido, sem texto extra."},
                    {"role": "user", "content": prompt}
                ],
                model='qwen/qwen3.8-27b',
                temperature=0.4,
                max_tokens=4000,
            )
            texto = chat.choices[0].message.content
            modelo_usado = 'Groq (qwen)'

        # 3) Extrai o JSON com segurança (remove cercas ```json e textos extras)
        adaptacao = None
        try:
            ini = texto.find('{')
            fim = texto.rfind('}')
            if ini != -1 and fim != -1 and fim > ini:
                adaptacao = jsonlib.loads(texto[ini:fim + 1])
        except Exception:
            adaptacao = None

        if not adaptacao:
            adaptacao = {
                "titulo": "Atividade adaptada",
                "instrucoes_gerais": "",
                "questoes": [{"numero": 1, "enunciado": texto}],
                "tempo_sugerido_minutos": 30,
                "estrategias_aplicadas": []
            }

        print(f"🧩 [INCLUSÃO] Adaptação gerada para {perfil.get('nome_aluno', '?')} ({tipo_nee}) com {modelo_usado}")
        return jsonify({
            "sucesso": True,
            "adaptacao": adaptacao,
            "prompt_usado": prompt,
            "modelo": modelo_usado
        })

    except Exception as e:
        import traceback
        traceback.print_exc()
        erro_str = str(e)
        if 'rate_limit' in erro_str.lower() or '429' in erro_str:
            return jsonify({
                "sucesso": False,
                "erro": "⏰ Limite de requisições da IA atingido. Aguarde alguns segundos e tente novamente."
            }), 429
        return jsonify({"sucesso": False, "erro": erro_str}), 500

# ========================================================================
# 📊 DIAGNÓSTICO: DESEMPENHO POR QUESTÃO (MAIS ACERTADAS / MAIS ERRADAS)
# ========================================================================
@app.route('/api/diagnostico_questoes/<int:id_avaliacao>', methods=['GET'])
def diagnostico_questoes(id_avaliacao):
    try:
        id_turma = request.args.get('id_turma')
        
        # 1. Buscar alunos (filtrados pela turma, se houver)
        query_alunos = supabase.table('alunos').select('id')
        if id_turma:
            query_alunos = query_alunos.eq('id_turma', int(id_turma))
        
        alunos = query_alunos.execute().data
        if not alunos:
            return jsonify({"sucesso": True, "questoes": []})
            
        ids_alunos = [a['id'] for a in alunos]
        
        # 2. Buscar questões da avaliação
        questoes = supabase.table('questoes') \
            .select('id, numero, gabarito') \
            .eq('id_avaliacao', id_avaliacao) \
            .order('numero') \
            .execute().data
            
        if not questoes:
            return jsonify({"sucesso": True, "questoes": []})
            
        # 3. Buscar todas as respostas desses alunos nesta prova
        respostas = supabase.table('respostas') \
            .select('id_questao, correta') \
            .in_('id_aluno', ids_alunos) \
            .eq('id_avaliacao', id_avaliacao) \
            .execute().data
            
        # 4. Agregar estatísticas por questão
        stats = {}
        for q in questoes:
            stats[q['id']] = {
                'numero': q['numero'],
                'total': 0,
                'acertos': 0,
                'gabarito': q.get('gabarito', '-')
            }
            
        for r in respostas:
            q_id = r['id_questao']
            if q_id in stats:
                stats[q_id]['total'] += 1
                if r.get('correta'):
                    stats[q_id]['acertos'] += 1
                    
        # 5. Calcular porcentagens e formatar
        resultado = []
        for q_id, data in stats.items():
            total = data['total']
            acertos = data['acertos']
            pct = round((acertos / total * 100), 1) if total > 0 else 0.0
            
            resultado.append({
                'numero': data['numero'],
                'total_respostas': total,
                'acertos': acertos,
                'erros': total - acertos,
                'taxa_acerto': pct,
                'gabarito': data['gabarito']
            })
            
        # 6. Ordenar: da menor taxa de acerto (mais errada) para a maior (mais acertada)
        resultado.sort(key=lambda x: x['taxa_acerto'])
        
        return jsonify({"sucesso": True, "questoes": resultado})
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

# ==========================================================
# 🚀 CORREÇÃO RÁPIDA: BUSCAR ALUNO + TURMA + PROVA (usa chave mestra, atravessa RLS)
# ==========================================================
@app.route('/api/dados_correcao_rapida/<int:id_aluno>', methods=['GET', 'OPTIONS'])
def dados_correcao_rapida(id_aluno):
    if request.method == 'OPTIONS':
        return '', 204
    try:
        aluno = supabase_admin.table('alunos') \
            .select('id, nome_completo, numero_chamada, id_turma') \
            .eq('id', id_aluno).maybe_single().execute()
        if not aluno.data:
            return jsonify({"sucesso": False, "erro": f"Aluno {id_aluno} não encontrado"}), 404

        a = aluno.data
        nome_turma = 'Turma não identificada'
        if a.get('id_turma'):
            t = supabase_admin.table('turmas').select('nome').eq('id', a['id_turma']).maybe_single().execute()
            if t.data:
                nome_turma = t.data['nome']

        # Última prova OBJETIVA da turma (para QRs antigos sem id_prova)
        id_prova = None
        if a.get('id_turma'):
            ps = supabase_admin.table('avaliacoes') \
                .select('id, nome, modo_correcao, tipo') \
                .eq('id_turma', a['id_turma']) \
                .order('id', desc=True).limit(20).execute()
            for pv in (ps.data or []):
                modo = str(pv.get('modo_correcao') or pv.get('tipo') or '').lower()
                if 'objet' in modo or 'omr' in modo or 'multipla' in modo or 'multiple' in modo:
                    id_prova = pv['id']
                    break

        return jsonify({
            "sucesso": True,
            "aluno": a,
            "nome_turma": nome_turma,
            "id_prova": id_prova
        })
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500

        # ========================================================================
# 🏷️ ROTA: GERAR ETIQUETAS DE QR CODE DA TURMA (PDF) - VERSÃO COMBO
# ========================================================================
@app.route('/api/etiquetas/<int:id_turma>', methods=['GET'])
def gerar_etiquetas_turma(id_turma):
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
        from reportlab.lib.units import cm
        from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
        from reportlab.lib.enums import TA_CENTER
        import io
        import qrcode

        # 🆕 1. Pegar o ID da prova que veio do site (se houver)
        id_prova = request.args.get('id_prova', type=int)

        # 2. Buscar nome da turma
        resp_turma = supabase_admin.table("turmas").select("nome").eq("id", id_turma).maybe_single().execute()
        nome_turma = resp_turma.data['nome'] if resp_turma.data else f"Turma {id_turma}"

        # 3. Buscar alunos da turma ordenados por número
        resp_alunos = supabase_admin.table("alunos").select("id, nome_completo, numero_chamada").eq("id_turma", id_turma).order("numero_chamada").execute()
        alunos = resp_alunos.data or []

        if not alunos:
            return "Nenhum aluno encontrado nesta turma.", 404

        # 4. Preparar o documento PDF
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=1*cm, leftMargin=1*cm, topMargin=1*cm, bottomMargin=1*cm)
        elements = []

        styles = getSampleStyleSheet()
        style_titulo = ParagraphStyle(name='Titulo', fontSize=16, alignment=TA_CENTER, spaceAfter=12)
        style_nome = ParagraphStyle(name='Nome', fontSize=10, alignment=TA_CENTER, spaceAfter=2)
        style_num = ParagraphStyle(name='Numero', fontSize=9, alignment=TA_CENTER, textColor='#666666')

        elements.append(Paragraph(f"Etiquetas de QR Code - {nome_turma}", style_titulo))
        elements.append(Spacer(1, 0.5*cm))

        # 5. Montar a tabela de etiquetas (3 colunas)
        dados_tabela = []
        linha_atual = []
        
        for aluno in alunos:
            nome = aluno.get('nome_completo', 'Sem nome')
            num = str(aluno.get('numero_chamada', ''))
            aluno_id = aluno['id']
            
            # 🆕 6. LÓGICA DO QR CODE: Se tiver prova, gera COMBO. Se não, genérico.
            if id_prova:
                qr_data = f"OMRALUNO:{id_prova}:{aluno_id}"
            else:
                qr_data = f"OMRCARD:{aluno_id}"
            
            # Gerar QR Code
            qr = qrcode.QRCode(version=1, box_size=4, border=1)
            qr.add_data(qr_data)
            qr.make(fit=True)
            img_qr = qr.make_image(fill_color="black", back_color="white")
            
            # Converter imagem para o formato do ReportLab
            img_buffer = io.BytesIO()
            img_qr.save(img_buffer, format='PNG')
            img_buffer.seek(0)
            qr_img = Image(img_buffer, width=2.5*cm, height=2.5*cm)
            
            celula = [
                qr_img,
                Paragraph(f"<b>{num}. {nome}</b>", style_nome),
                Paragraph(nome_turma, style_num)
            ]
            linha_atual.append(celula)
            
            # A cada 3 etiquetas, fecha a linha
            if len(linha_atual) == 3:
                dados_tabela.append(linha_atual)
                linha_atual = []
        
        # Completa a última linha se faltar
        if linha_atual:
            while len(linha_atual) < 3:
                linha_atual.append("")
            dados_tabela.append(linha_atual)

        # 7. Estilo da tabela
        tbl_style = TableStyle([
            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('LEFTPADDING', (0, 0), (-1, -1), 6),
            ('RIGHTPADDING', (0, 0), (-1, -1), 6),
        ])

        col_widths = [6.3*cm, 6.3*cm, 6.3*cm] # 3 colunas na folha A4
        tbl = Table(dados_tabela, colWidths=col_widths)
        tbl.setStyle(tbl_style)
        elements.append(tbl)

        # 8. Gerar e enviar o PDF
        doc.build(elements)
        buffer.seek(0)

        nome_arquivo = f"etiquetas_{nome_turma.replace(' ', '_')}.pdf"
        return send_file(buffer, mimetype='application/pdf', as_attachment=True, download_name=nome_arquivo)

    except Exception as e:
        import traceback
        traceback.print_exc()
        return f"Erro ao gerar etiquetas: {str(e)}", 500

# ========================================================================
# ✍️ CORREÇÃO DISSERTATIVA COM IA (QWEN 3.8 VISION) - MULTI-PÁGINA COM LOTES
# ========================================================================
@app.route('/api/corrigir_dissertativa', methods=['POST', 'OPTIONS'])
def corrigir_dissertativa():
    if request.method == 'OPTIONS':
        return '', 204
    try:
        import json
        from groq import Groq

        data = request.json
        prompt = data.get('prompt', '')
        imagens = data.get('imagens', [])

        if not prompt:
            return jsonify({"sucesso": False, "erro": "Prompt não enviado."}), 400
        if not imagens:
            return jsonify({"sucesso": False, "erro": "Nenhuma imagem enviada."}), 400

        chave = os.getenv("GROQ_API_KEY")
        if not chave:
            return jsonify({"sucesso": False, "erro": "Nenhuma chave Groq configurada no servidor."}), 500

        client = Groq(api_key=chave)
        MAX_IMG = 3  # limite do Qwen por chamada

        # Divide as páginas em lotes de até 3
        lotes = [imagens[i:i + MAX_IMG] for i in range(0, len(imagens), MAX_IMG)]
        print(f"📸 [QWEN] {len(imagens)} página(s) -> {len(lotes)} lote(s)")

        respostas_mescadas = {}  # numero -> objeto da questão

        for idx, lote in enumerate(lotes):
            conteudo = [{"type": "text", "text": prompt}]
            for img in lote:
                mime = img.get('mime', 'image/jpeg')
                b64 = img.get('data', '')
                if b64:
                    conteudo.append({
                        "type": "image_url",
                        "image_url": {"url": f"data:{mime};base64,{b64}"}
                    })

            completion = client.chat.completions.create(
                model="qwen/qwen3.8-27b",
                messages=[{"role": "user", "content": conteudo}],
                temperature=0.1,
                max_tokens=2000
            )

            texto = completion.choices[0].message.content
            texto = texto.replace("```json", "").replace("```", "").strip()

            try:
                analise = json.loads(texto)
                if isinstance(analise, dict):
                    analise = analise.get("respostas", analise.get("questoes", []))
                for item in analise:
                    num = item.get("numero")
                    if num is not None:
                        respostas_mescadas[int(num)] = item
            except Exception as pe:
                print(f"⚠️ [QWEN] Lote {idx+1} não retornou JSON válido: {pe}")

        lista_final = [respostas_mescadas[k] for k in sorted(respostas_mescadas.keys())]

        if not lista_final:
            return jsonify({"sucesso": False, "erro": "A IA não retornou nenhuma questão. Verifique a legibilidade das fotos."}), 500

        return jsonify({"sucesso": True, "texto": json.dumps(lista_final)})

    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({"sucesso": False, "erro": str(e)}), 500
    
    
# ========================================================================
# 📚 ROTA: GERAR REFORÇO (APOIO PEDAGÓGICO) - USA O MESMO PADRÃO DA IA_GERAL
# ========================================================================
@app.route('/api/gerar_reforco', methods=['POST', 'OPTIONS'])
def gerar_reforco():
    # 1. Responder ao preflight do CORS
    if request.method == 'OPTIONS':
        return '', 204
        
    try:
        data = request.json
        ae_defasada = data.get('ae_defasada', '')
        contexto = data.get('contexto', '')
        id_aluno = data.get('id_aluno')
        
        if not ae_defasada:
            return jsonify({'sucesso': False, 'erro': 'AE defasada não informada'}), 400
            
        print(f"📚 [GERAR_REFORCO] AE: {ae_defasada}, Aluno: {id_aluno}")
        
        # 2. Pega a chave da Groq do Render (MESMO PADRÃO DA IA_GERAL)
        import os
        groq_key = os.environ.get('GROQ_API_KEY')
        if not groq_key:
            print("❌ [GERAR_REFORCO] Chave GROQ_API_KEY não configurada!")
            return jsonify({
                'sucesso': False, 
                'erro': 'Chave da IA não configurada no servidor.'
            }), 500
        
        print(f"🔑 [GERAR_REFORCO] Chave Groq: {groq_key[:10]}...")
        
        # 3. Chama a Groq (MESMO PADRÃO DA IA_GERAL)
        from openai import OpenAI
        client = OpenAI(
            api_key=groq_key,
            base_url="https://api.groq.com/openai/v1"
        )
        
        # 🎯 MESMO MODELO QUE JÁ FUNCIONA
        modelo = 'qwen/qwen3.8-27b'
        
        # Monta o prompt pedagógico
        prompt = f"""Você é um professor especialista em recuperação de aprendizagem.

Gere uma ATIVIDADE DE REFORÇO personalizada para um aluno em acompanhamento pedagógico.

DADOS:
- AE/Habilidade defasada: {ae_defasada}
- Contexto informado pelo professor: {contexto if contexto else 'Sem contexto adicional'}

A atividade deve conter:
1. 📖 Explicação simples da habilidade (2-3 parágrafos, linguagem acessível)
2. ✏️ 1 exemplo resolvido passo a passo
3. 📝 5 questões graduadas (fácil → médio → difícil)
4. ✅ Gabarito comentado ao final

Use linguagem acolhedora, sem constranger o aluno. Contextualize com situações do cotidiano.
Formato: texto organizado, pronto para imprimir."""
        
        print(f"🚀 [GERAR_REFORCO] Chamando Groq com modelo {modelo}...")
        
        chat_completion = client.chat.completions.create(
            messages=[
                {
                    "role": "system",
                    "content": "Você é um professor especialista em educação brasileira, com profundo conhecimento da BNCC, Currículo Paulista e descritores SAEB. Responda sempre em português do Brasil, com linguagem clara e didática."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            model=modelo,
            temperature=0.7,
            max_tokens=4000,
        )
        
        texto_final = chat_completion.choices[0].message.content
        print(f"✅ [GERAR_REFORCO] Sucesso! Resposta com {len(texto_final)} caracteres")
        
        return jsonify({
            'sucesso': True, 
            'atividade': texto_final
        })
        
    except Exception as e:
        import traceback
        erro_detalhado = traceback.format_exc()
        print(f"❌ [GERAR_REFORCO] ERRO DETALHADO:\n{erro_detalhado}")
        
        erro_str = str(e).lower()
        if 'rate_limit' in erro_str or '429' in erro_str:
            return jsonify({
                'sucesso': False, 
                'erro': '⏰ Limite de requisições atingido. Aguarde alguns segundos e tente novamente.'
            }), 429
        
        if 'api_key' in erro_str or 'authentication' in erro_str or '401' in erro_str:
            return jsonify({
                'sucesso': False, 
                'erro': '🔑 Chave da API inválida. Contate o administrador.'
            }), 401
        
        return jsonify({
            'sucesso': False, 
            'erro': f'Erro interno: {str(e)[:200]}'
        }), 500

# ========================================================================
# 🤖 ROTA: GERAR ATIVIDADE ADAPTADA (AEE/INCLUSÃO)
# ========================================================================
@app.route('/api/gerar_atividade_adaptada', methods=['POST', 'OPTIONS'])
def gerar_atividade_adaptada():
    # 1. Responder ao preflight do CORS
    if request.method == 'OPTIONS':
        return '', 204
        
    try:
        data = request.json
        tipo_nee = data.get('tipo_nee', 'NEE')
        habilidade = data.get('habilidade', '')
        ano = data.get('ano', '')
        tipo_adaptacao = data.get('tipo_adaptacao', 'automatica')
        instrucoes = data.get('instrucoes', '')
        
        if not habilidade:
            return jsonify({'sucesso': False, 'erro': 'Habilidade/conteúdo não informado'}), 400
            
        print(f"🤖 [GERAR_ADAPTADA] NEE: {tipo_nee}, Habilidade: {habilidade}, Ano: {ano}")
        
        # 2. Pega a chave da Groq (MESMO PADRÃO DO GERAR_REFORCO)
        import os
        groq_key = os.environ.get('GROQ_API_KEY')
        if not groq_key:
            print("❌ [GERAR_ADAPTADA] Chave GROQ_API_KEY não configurada!")
            return jsonify({
                'sucesso': False, 
                'erro': 'Chave da IA não configurada no servidor.'
            }), 500
        
        # 3. Chama a Groq (MESMO PADRÃO)
        from openai import OpenAI
        client = OpenAI(
            api_key=groq_key,
            base_url="https://api.groq.com/openai/v1"
        )
        
        # 🎯 MESMO MODELO QUE JÁ FUNCIONA
        modelo = 'qwen/qwen3.8-27b'
        
        # Adaptações específicas por tipo de NEE
        adaptacoes = {
            'TEA': 'Use linguagem clara e direta. Estruture com tópicos visuais. Evite metáforas complexas. Inclua rotina previsível. Use reforço positivo.',
            'TDAH': 'Divida em blocos curtos (máx 5 questões). Inclua pausas sugeridas. Use linguagem motivadora. Varie tipos de atividade.',
            'Deficiência Visual': 'Use fonte grande (14pt+). Descreva imagens detalhadamente. Use alto contraste. Evite dependência visual excessiva.',
            'Deficiência Auditiva': 'Priorize instruções escritas. Use apoio visual (diagramas, imagens). Evite dependência de áudio.',
            'Deficiência Intelectual': 'Use linguagem simples e concreta. Inclua exemplos do cotidiano. Reduza complexidade. Use apoio visual.',
            'AH/SD': 'Inclua desafios extras. Proponha aprofundamento. Estimule criatividade. Ofereça problemas abertos.',
            'Múltiplas': 'Combine adaptações visuais, simplificação linguística e apoio concreto.'
        }
        
        adaptacao_texto = adaptacoes.get(tipo_nee, 'Adapte conforme as necessidades do aluno.')
        
        # Monta o prompt pedagógico específico para NEE
        prompt = f"""Você é um especialista em educação especial e inclusão escolar no Brasil.

Crie uma ATIVIDADE ADAPTADA para aluno com Necessidade Educacional Especial (NEE).

DADOS DO ALUNO:
- Tipo de NEE: {tipo_nee}
- Ano escolar: {ano if ano else 'não informado'}
- Habilidade BNCC/Conteúdo: {habilidade}
- Tipo de adaptação solicitada: {tipo_adaptacao}
- Instruções adicionais: {instrucoes if instrucoes else 'Nenhuma'}

DIRETRIZES DE ADAPTAÇÃO PARA {tipo_nee}:
{adaptacao_texto}

A atividade deve conter:
1. 📌 Título claro da atividade
2. 🎯 Objetivo de aprendizagem (adaptado)
3. 📖 Explicação simples da habilidade (linguagem acessível)
4. ✏️ 1 exemplo resolvido passo a passo (com apoio visual descrito)
5. 📝 5 questões graduadas (fácil → médio → difícil), adaptadas conforme a NEE
6. ✅ Gabarito comentado
7. 🧰 Sugestões de recursos de apoio (materiais concretos, tecnologia assistiva)
8. ⏰ Tempo sugerido e pausas recomendadas

Use linguagem acolhedora, sem constranger o aluno. Contextualize com situações do cotidiano brasileiro.
Formato: texto organizado, pronto para imprimir em fonte grande."""
        
        print(f"🚀 [GERAR_ADAPTADA] Chamando Groq com modelo {modelo}...")
        
        chat_completion = client.chat.completions.create(
            messages=[
                {
                    "role": "system",
                    "content": "Você é um especialista em educação especial e inclusão escolar no Brasil, com profundo conhecimento da BNCC, das Diretrizes Nacionais para Educação Especial e das adaptações curriculares. Responda sempre em português do Brasil, com linguagem clara, didática e acolhedora."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            model=modelo,
            temperature=0.7,
            max_tokens=4000,
        )
        
        texto_final = chat_completion.choices[0].message.content
        print(f"✅ [GERAR_ADAPTADA] Sucesso! Resposta com {len(texto_final)} caracteres")
        
        return jsonify({
            'sucesso': True, 
            'atividade': texto_final
        })
        
    except Exception as e:
        import traceback
        erro_detalhado = traceback.format_exc()
        print(f"❌ [GERAR_ADAPTADA] ERRO DETALHADO:\n{erro_detalhado}")
        
        erro_str = str(e).lower()
        if 'rate_limit' in erro_str or '429' in erro_str:
            return jsonify({
                'sucesso': False, 
                'erro': '⏰ Limite de requisições atingido. Aguarde alguns segundos e tente novamente.'
            }), 429
        
        if 'api_key' in erro_str or 'authentication' in erro_str or '401' in erro_str:
            return jsonify({
                'sucesso': False, 
                'erro': '🔑 Chave da API inválida. Contate o administrador.'
            }), 401
        
        return jsonify({
            'sucesso': False, 
            'erro': f'Erro interno: {str(e)[:200]}'
        }), 500

# No seu app.py (certifique-se de que 'request' está importado no topo: from flask import Flask, request, jsonify)

@app.route("/api/agente/sugerir_adaptacao", methods=["GET", "POST"])
@requer_auth  # <--- ADICIONE ESTA LINHA AQUI
def sugerir_adaptacao():
    # ... (o resto do código continua igual)
    """Rota que sugere adaptação pedagógica (aceita GET para teste e POST para o app)"""
    try:
        # 1. Verifica se veio por GET (navegador) ou POST (frontend)
        if request.method == "GET":
            aluno_id = request.args.get("aluno_id", "23") # Padrão 23 para teste fácil
            disciplina = request.args.get("disciplina", "Matemática")
            tema = request.args.get("tema", "Frações")
        else:
            dados = request.json
            aluno_id = str(dados.get("aluno_id", "23"))
            disciplina = dados.get("disciplina", "Matemática")
            tema = dados.get("tema", "Frações")
        
        # 2. Chama o cérebro do agente
        from agente.core import executar_agente
        
        sugestao_ia = executar_agente(
            objetivo=f"Sugira uma adaptação pedagógica para uma atividade de {disciplina} sobre {tema}.",
            contexto={"aluno_id": aluno_id, "disciplina": disciplina, "tema": tema}
        )
        
        return {
            "sucesso": True,
            "aluno_testado": aluno_id,
            "sugestao_ia": sugestao_ia
        }, 200
        
    except Exception as e:
        return {"sucesso": False, "erro": str(e)}, 500

# ========================================================================
# NOVA ROTA — Etapa B: Salvar sugestão no prontuário
# ========================================================================
from functools import wraps

def requer_auth(f):
    @wraps(f)
    def decorada(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')
        if not auth_header.startswith('Bearer '):
            return {"sucesso": False, "erro": "Não autenticado"}, 401
        # Opcional: validar token com supabase.auth.get_user()
        return f(*args, **kwargs)
    return decorada

@app.route("/api/agente/salvar_sugestao", methods=["POST"])
@requer_auth
def salvar_sugestao():
    """Salva a sugestão do agente no prontuário do aluno (adaptacoes_geradas)"""
    try:
        dados = request.json
        
        aluno_id = dados.get("aluno_id")
        perfil_nee_id = dados.get("perfil_nee_id")
        tema = dados.get("tema", "")
        disciplina = dados.get("disciplina", "")
        texto_sugestao = dados.get("texto_sugestao", "")
        feedback = dados.get("feedback", "aprovada")  # aprovada/editada/recusada
        texto_editado = dados.get("texto_editado", "")
        prompt_usado = dados.get("prompt_usado", "")
        professor_email = dados.get("professor_email", "")
        
        if not aluno_id or not texto_sugestao:
            return {"sucesso": False, "erro": "aluno_id e texto_sugestao são obrigatórios"}, 400
        
        # Monta os JSONs obrigatórios
        atividade_original = {
            "tema": tema,
            "disciplina": disciplina,
            "contexto": "Solicitação de adaptação via Agente IA (piloto)"
        }
        
        atividade_adaptada = {
            "texto": texto_sugestao,
            "texto_editado": texto_editado if feedback == "editada" else None,
            "svg_referencia": "parametrico:fracao_pizza?partes=8",
            "tipo_adaptacao": "sugestao_agente_ia",
            "feedback": feedback
        }
        
        # Insere no banco
        resultado = supabase.table("adaptacoes_geradas").insert({
            "aluno_id": aluno_id,
            "perfil_nee_id": perfil_nee_id,  
            "atividade_original": atividade_original,
            "atividade_adaptada": atividade_adaptada,
            "prompt_usado": prompt_usado,
            "feedback_professor": feedback,
            "comentario_feedback": texto_editado if feedback == "editada" else None,
            "gerado_por": professor_email or "agente_ia_piloto",
            "criado_em": datetime.now().isoformat()
        }).execute()
        
        return {
            "sucesso": True,
            "mensagem": f"Sugestão {feedback} registrada no prontuário.",
            "id_registro": resultado.data[0]["id"] if resultado.data else None
        }, 201
        
    except Exception as e:
        return {"sucesso": False, "erro": str(e)}, 500

# No seu app.py

@app.route("/api/agente/diagnostico_groq", methods=["GET"])
def diagnostico_groq():
    """Verifica se a Groq está configurada e lista modelos disponíveis"""
    try:
        from groq import Groq
        
        # 1. Verifica se a chave existe
        groq_key = os.getenv("GROQ_API_KEY")
        if not groq_key:
            return {
                "sucesso": False,
                "erro": "GROQ_API_KEY não está configurada no Render!",
                "dica": "Vá em Render -> Seu Serviço -> Environment -> Adicione GROQ_API_KEY"
            }, 400
        
        # 2. Tenta conectar com a Groq
        client = Groq(api_key=groq_key)
        
        # 3. Lista os modelos disponíveis
        modelos = client.models.list()
        modelos_disponiveis = [m.id for m in modelos.data]
        
        return {
            "sucesso": True,
            "mensagem": "Conexão com Groq OK!",
            "chave_configurada": f"{groq_key[:10]}...{groq_key[-5:]}",  # Mostra só um pedaço
            "total_modelos": len(modelos_disponiveis),
            "modelos_disponiveis": modelos_disponiveis[:10]  # Mostra os 10 primeiros
        }, 200
        
    except Exception as e:
        return {
            "sucesso": False,
            "erro": str(e),
            "dica": "Verifique se a GROQ_API_KEY está correta no Render"
        }, 500

# ==========================================================
# 🚀 INICIALIZAÇÃO DO SERVIDOR (DEVE SER A ÚLTIMA COISA NO ARQUIVO!)
# ==========================================================
if __name__ == '__main__':
    print("🚨🚨 OMR SISTEMA 2.0 - BACKEND COMPLETO 🚨")
    print(f"🔗 Supabase URL: {SUPABASE_URL}")
    print(f"🔑 Gemini chaves: {len(GEMINI_CHAVES)} configurada(s)")
    print(f"🤖 Modelos Gemini: {GEMINI_MODELOS}")
    print(f"📄 Relatórios PDF: {'✅ ATIVOS' if PDF_OK else '❌ INATIVOS'}")
    
    port = int(os.environ.get("PORT", 10000))
    print(f"📡 Servidor rodando na porta: {port}")
    
    app.run(host='0.0.0.0', port=port, debug=False)