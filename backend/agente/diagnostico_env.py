# diagnostico_env.py (na raiz do backend, ao lado do testar_ferramenta.py)
import os
from dotenv import load_dotenv

# Carrega o .env
load_dotenv()

# Pega as variáveis
url = os.getenv("SUPABASE_URL")
key = os.getenv("SUPABASE_KEY")

print("=== DIAGNÓSTICO DO .env ===")
print(f"SUPABASE_URL: {url}")
print(f"SUPABASE_KEY (primeiros 20 chars): {key[:20] if key else 'NÃO ENCONTRADA'}...")
print(f"Tamanho da chave: {len(key) if key else 0} caracteres")
print("===========================")

if not url or not key:
    print("\n❌ PROBLEMA: Variáveis não foram carregadas!")
    print("Possíveis causas:")
    print("1. O arquivo .env não existe na pasta atual")
    print("2. O .env existe, mas está vazio ou com nomes errados")
    print("3. O .env está em outra pasta")
else:
    print("\n✅ Variáveis encontradas!")
    print("Se ainda der erro de API key, o problema é:")
    print("- A chave está errada (copiou errado do Supabase)")
    print("- Você usou a chave 'anon' em vez de 'service_role'")
    
