# agente/core.py
import os
import json
from groq import Groq
from agente.tools import buscar_perfil_aluno

# Inicializa o cliente Groq (a chave já deve estar no Render, ou coloque no .env local)
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# O "Prompt de Sistema" é a alma do agente. É aqui que ensinamos ele a ser pedagogo.
PROMPT_SISTEMA = """
Você é o Robô Assistente do OMR 2.0, um co-piloto pedagógico especializado em inclusão.
Sua missão é analisar dados de alunos e sugerir adaptações práticas para professores.

REGRAS:
1. Analise o 'tipo_nee' e as 'estrategias_preferenciais' do aluno.
2. Se o aluno for TDAH ou TEA, priorize estratégias visuais e exemplos resolvidos.
3. Seja empático, direto e profissional (linguagem de professor para professor).
4. Se faltar alguma informação crucial, peça ao professor.
"""

# Definimos quais ferramentas o agente tem permissão para usar
FERRAMENTAS_DISPONIVEIS = [
    {
        "type": "function",
        "function": {
            "name": "buscar_perfil_aluno",
            "description": "Busca o perfil de inclusão do aluno (TDAH, TEA, estratégias preferenciais, tempo extra). Use SEMPRE antes de sugerir adaptações.",
            "parameters": {
                "type": "object",
                "properties": {
                    "aluno_id": {
                        "type": "string",
                        "description": "O ID do aluno no sistema (ex: '23')"
                    }
                },
                "required": ["aluno_id"]
            }
        }
    }
]

def executar_agente(objetivo: str, contexto: dict):
    """
    O Loop principal do Agente (ReAct simplificado)
    """
    mensagens = [
        {"role": "system", "content": PROMPT_SISTEMA},
        {"role": "user", "content": f"Objetivo: {objetivo}\n\nContexto inicial: {json.dumps(contexto)}"}
    ]

    # 1. PENSAR: Manda a situação para a Groq
    resposta = client.chat.completions.create(
        model="llama-3.3-70b-versatile", # Modelo rápido e poderoso da Groq
        messages=mensagens,
        tools=FERRAMENTAS_DISPONIVEIS,
        tool_choice="auto"
    )
    
    msg = resposta.choices[0].message
    mensagens.append(msg)

    # 2. AGIR: Se a IA decidiu chamar uma ferramenta...
    if msg.tool_calls:
        for tool_call in msg.tool_calls:
            nome_funcao = tool_call.function.name
            args = json.loads(tool_call.function.arguments)
            
            # Executa a função real que criamos antes!
            if nome_funcao == "buscar_perfil_aluno":
                resultado_real = buscar_perfil_aluno(args["aluno_id"])
                
                # 3. OBSERVAR: Devolve o resultado real para a IA continuar pensando
                mensagens.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "name": nome_funcao,
                    "content": json.dumps(resultado_real)
                })
                
                # 4. PENSAR DE NOVO: A IA agora tem os dados reais e vai gerar a resposta final
                resposta_final = client.chat.completions.create(
                    model="llama-3.3-70b-versatile",
                    messages=mensagens
                )
                return resposta_final.choices[0].message.content

    # Se não chamou ferramenta, retorna a resposta direta
    return msg.content