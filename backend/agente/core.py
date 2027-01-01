# agente/core.py
import os
import json
from groq import Groq
from agente.tools import buscar_perfil_aluno, buscar_svg_tematico  # <-- UMA SÓ LINHA

# Inicializa o cliente Groq
client = Groq(api_key=os.getenv("GROQ_API_KEY"))

# O "Prompt de Sistema" é a alma do agente
PROMPT_SISTEMA = """
Você é o Robô Assistente do OMR 2.0, um co-piloto pedagógico especializado em inclusão.
Sua missão é analisar dados de alunos e sugerir adaptações práticas para professores.

REGRAS:
1. SEMPRE comece consultando o perfil do aluno (buscar_perfil_aluno) antes de sugerir qualquer adaptação.
2. Analise o 'tipo_nee' e as 'estrategias_preferenciais' do aluno.
3. Se o aluno tiver preferência por estratégias visuais, busque um SVG temático (buscar_svg_tematico).
4. Se o aluno for TDAH ou TEA, priorize estratégias visuais e exemplos resolvidos.
5. Seja empático, direto e profissional (linguagem de professor para professor).
6. Mencione os recursos visuais sugeridos (SVGs) na sua resposta final.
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
    },
    {
        "type": "function",
        "function": {
            "name": "buscar_svg_tematico",
            "description": "Busca um SVG temático (ilustração visual) para usar na atividade pedagógica. Use quando o aluno tiver preferência por estratégias visuais ou quando o tema se beneficiar de uma imagem (ex: frações, geometria).",
            "parameters": {
                "type": "object",
                "properties": {
                    "tema": {
                        "type": "string",
                        "description": "Tema da atividade (ex: 'frações', 'geometria', 'adição')"
                    },
                    "disciplina": {
                        "type": "string",
                        "description": "Disciplina (ex: 'Matemática', 'Ciências')"
                    }
                },
                "required": ["tema"]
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
        model="openai/gpt-oss-120b",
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
            
            # Executa a função real baseada no nome
            if nome_funcao == "buscar_perfil_aluno":
                resultado_real = buscar_perfil_aluno(args["aluno_id"])
                
            elif nome_funcao == "buscar_svg_tematico":
                resultado_real = buscar_svg_tematico(
                    tema=args.get("tema", ""),
                    disciplina=args.get("disciplina", "Matemática")
                )
            else:
                resultado_real = {"erro": f"Ferramenta desconhecida: {nome_funcao}"}
            
            # 3. OBSERVAR: Devolve o resultado real para a IA continuar pensando
            mensagens.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "name": nome_funcao,
                "content": json.dumps(resultado_real)
            })
        
        # 4. PENSAR DE NOVO: A IA agora tem os dados reais e vai gerar a resposta final
        resposta_final = client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=mensagens,
            tools=FERRAMENTAS_DISPONIVEIS,
            tool_choice="none"  # <--- FORÇA A IA A GERAR TEXTO, NÃO CHAMAR FERRAMENTA
        )
        return resposta_final.choices[0].message.content

    # Se não chamou ferramenta, retorna a resposta direta
    return msg.content