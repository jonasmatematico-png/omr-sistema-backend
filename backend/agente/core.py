# agente/core.py
import os
import json
from groq import Groq
from agente.tools import buscar_perfil_aluno, buscar_svg_tematico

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
7. Quando tiver todas as informações necessárias, gere a resposta final em texto. NÃO chame mais ferramentas.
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

# Mapeamento das funções disponíveis
FUNCOES_DISPONIVEIS = {
    "buscar_perfil_aluno": buscar_perfil_aluno,
    "buscar_svg_tematico": buscar_svg_tematico,
}

def executar_agente(objetivo: str, contexto: dict, max_iteracoes=5):
    """
    Loop ReAct completo: pensa, age, observa e repete até gerar resposta final.
    """
    mensagens = [
        {"role": "system", "content": PROMPT_SISTEMA},
        {"role": "user", "content": f"Objetivo: {objetivo}\n\nContexto inicial: {json.dumps(contexto)}"}
    ]

    for iteracao in range(max_iteracoes):
        print(f"\n🔄 Iteração {iteracao + 1}/{max_iteracoes}")
        
        # 1. PENSAR: Chama a Groq com as ferramentas disponíveis
        resposta = client.chat.completions.create(
            model="openai/gpt-oss-120b",
            messages=mensagens,
            tools=FERRAMENTAS_DISPONIVEIS,
            tool_choice="auto"
        )
        
        msg = resposta.choices[0].message
        mensagens.append(msg)

        # 2. Se NÃO há tool_calls, a IA gerou a resposta final!
        if not msg.tool_calls:
            print("✅ IA gerou resposta final!")
            return msg.content

        # 3. AGIR: Executa cada ferramenta chamada
        print(f"🛠️ IA chamou {len(msg.tool_calls)} ferramenta(s)")
        for tool_call in msg.tool_calls:
            nome_funcao = tool_call.function.name
            args = json.loads(tool_call.function.arguments)
            
            print(f"   → Executando: {nome_funcao}({args})")
            
            # Executa a função real
            if nome_funcao in FUNCOES_DISPONIVEIS:
                resultado_real = FUNCOES_DISPONIVEIS[nome_funcao](**args)
            else:
                resultado_real = {"erro": f"Ferramenta desconhecida: {nome_funcao}"}
            
            print(f"   ✅ Resultado: {json.dumps(resultado_real, ensure_ascii=False)[:100]}...")
            
            # 4. OBSERVAR: Devolve o resultado para a IA
            mensagens.append({
                "role": "tool",
                "tool_call_id": tool_call.id,
                "name": nome_funcao,
                "content": json.dumps(resultado_real, ensure_ascii=False)
            })
    
    # Se estourou o limite de iterações
    return "⚠️ O agente atingiu o limite de iterações sem gerar resposta final. Tente novamente com um objetivo mais específico."