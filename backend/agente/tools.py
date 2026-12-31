# agente/tools.py
import os
from supabase import create_client, Client

# 1. Tenta importar o cliente já criado no app.py (evita duplicidade)
# Se der erro (ex: importação circular), ele cria um novo (funciona no Render)
try:
    from app import supabase
except ImportError:
    supabase: Client = create_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_KEY")
    )

# ═══════════════════════════════════════════════════════
# FERRAMENTA 1: Buscar perfil do aluno (TEA/TDAH)
# ═══════════════════════════════════════════════════════
def buscar_perfil_aluno(aluno_id: str) -> dict:
    """
    Busca o perfil de inclusão do aluno no Supabase.
    Use SEMPRE antes de adaptar qualquer atividade.
    """
    try:
        resultado = supabase.table("perfis_inclusao") \
            .select("*") \
            .eq("aluno_id", aluno_id) \
            .execute()
        
        if resultado.data:
            return resultado.data[0]
        else:
            return {
                "aluno_id": aluno_id,
                "nivel": "neurotipico",
                "observacoes": "Nenhum perfil de inclusão cadastrado"
            }
    except Exception as e:
        return {
            "erro": str(e),
            "aluno_id": aluno_id,
            "nivel": "neurotipico"
        }