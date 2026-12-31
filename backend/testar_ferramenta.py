# testar_ferramenta.py (na raiz do backend)
from agente.tools import buscar_perfil_aluno

# Teste com um aluno real do seu sistema (substitua pelo ID real)
aluno_teste_id = "1"  # ← Troque por um ID real do seu Supabase

resultado = buscar_perfil_aluno(aluno_teste_id)
print("Resultado da busca:")
print(resultado)