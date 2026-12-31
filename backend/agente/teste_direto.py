# teste_direto.py
from supabase import create_client

# 1. PEGUE ESSAS DUAS INFORMAÇÕES NO RENDER OU NO SUPABASE
# Vá em: Render -> Seu Serviço -> Environment Variables
# Ou no Supabase -> Settings -> API
SUPABASE_URL = "https://mkqnaiuplkqiitwxltli.supabase.co"  # Ex: https://xyz.supabase.co
SUPABASE_KEY = "sb-publisheable_r-Tqi1nqa8Q6iDURFV14rO_W2wFuZoK" # A chave longa que começa com eyJ...

# 2. Cria o cliente na mão só para este teste
supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

def buscar_perfil_aluno(aluno_id: str) -> dict:
    try:
        resultado = supabase.table("perfis_inclusao") \
            .select("*") \
            .eq("aluno_id", aluno_id) \
            .execute()
        
        if resultado.data:
            return resultado.data[0]
        else:
            return {"aluno_id": aluno_id, "nivel": "neurotipico", "observacoes": "Não cadastrado"}
    except Exception as e:
        return {"erro": str(e)}

# 3. Testa
print("🔍 Buscando aluno '1'...")
resultado = buscar_perfil_aluno("1") # Troque "1" por um ID que você sabe que existe
print("✅ Resultado:", resultado)