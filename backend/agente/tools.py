# agente/tools.py
from dotenv import load_dotenv
from supabase import create_client
import os

# Carrega as variáveis do .env
load_dotenv()

# Conexão com Supabase
supabase = create_client(
    os.getenv("SUPABASE_URL"),
    os.getenv("SUPABASE_KEY")
)

def buscar_perfil_aluno(aluno_id: str) -> dict:
    """
    Busca o perfil de inclusão do aluno (TEA, TDAH, neurotípico).
    
    Use SEMPRE antes de adaptar qualquer atividade.
    
    Args:
        aluno_id: ID do aluno no Supabase
    
    Returns:
        dict com dados do perfil (nivel, observacoes, etc)
    """
    try:
        resultado = supabase.table("perfis_inclusao") \
            .select("*") \
            .eq("aluno_id", aluno_id) \
            .execute()
        
        if resultado.data:
            return resultado.data[0]
        else:
            # Se não encontrar, retorna perfil padrão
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