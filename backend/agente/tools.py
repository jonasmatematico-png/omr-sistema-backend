# agente/tools.py
import os
from supabase import create_client, Client

try:
    from app import supabase
except ImportError:
    supabase: Client = create_client(
        os.getenv("SUPABASE_URL"),
        os.getenv("SUPABASE_KEY")
    )

def buscar_perfil_aluno(aluno_id: str) -> dict:
    """
    Busca o perfil de inclusão do aluno no Supabase.
    Use SEMPRE antes de adaptar qualquer atividade.
    """
    try:
        # MUDOU AQUI: de "perfis_inclusao" para "perfis_nee"
        resultado = supabase.table("perfis_nee") \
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

    # ═══════════════════════════════════════════════════════
# FERRAMENTA 2: Buscar SVG temático para ilustração visual
# ═══════════════════════════════════════════════════════
def buscar_svg_tematico(tema: str, disciplina: str = "Matemática") -> dict:
    """
    Busca um SVG temático no banco para ilustrar uma atividade pedagógica.
    Use quando precisar de recurso visual para explicar um conceito.
    
    Args:
        tema: Tema da atividade (ex: 'frações', 'geometria', 'adição')
        disciplina: Disciplina (padrão: 'Matemática')
    
    Returns:
        dict com caminho do SVG, descrição e tags
    """
    try:
        # Busca por tema similar (ILIKE) e disciplina
        resultado = supabase.table("atividades_svg") \
            .select("id, tema, descricao, caminho_svg, tags") \
            .ilike("tema", f"%{tema}%") \
            .eq("disciplina", disciplina) \
            .limit(3) \
            .execute()
        
        if resultado.data:
            return {
                "encontrado": True,
                "total": len(resultado.data),
                "svgs": resultado.data
            }
        else:
            # Se não achar exato, tenta buscar só por disciplina
            resultado_fallback = supabase.table("atividades_svg") \
                .select("id, tema, descricao, caminho_svg, tags") \
                .eq("disciplina", disciplina) \
                .limit(3) \
                .execute()
            
            if resultado_fallback.data:
                return {
                    "encontrado": True,
                    "total": len(resultado_fallback.data),
                    "svgs": resultado_fallback.data,
                    "observacao": "Busca genérica (tema não encontrado exato)"
                }
            else:
                return {
                    "encontrado": False,
                    "mensagem": f"Nenhum SVG encontrado para '{tema}' em {disciplina}"
                }
    except Exception as e:
        return {
            "erro": str(e),
            "encontrado": False
        }