# Inteligência de território para prospecção

Sistema de apoio a profissionais de prospecção comercial: descobre pontos
de venda de um produto num território, classifica quem tem perfil de
revenda, ordena uma fila de abordagem e mede se a ordem está certa.

Primeiro caso: lojas exclusivas de motos elétricas e autopropelidos,
piloto limitado em Governador Valadares-MG. A estrutura serve para
outros produtos trocando termos de busca, classes e regra de aderência.

## Como funciona

1. Descoberta: lojas candidatas de fontes públicas, com fonte e data
   registradas por sinal.
2. Limpeza: deduplicação por nome e endereço; empresa e unidade são
   coisas diferentes, filial é ponto abordável próprio.
3. Classificação explicável: classe principal, atributos separados
   (franquia, vende para revenda) e três notas com motivos visíveis,
   aderência, contactabilidade e momento. Confiança é separada da nota.
4. Fila priorizada para revisão humana. Nada é abordado automaticamente.
5. Medição: amostra rotulada por quem conhece o mercado, precisão no
   topo da fila e critério de aprovação definido antes de construir,
   pelo menos 14 dos top 20 sendo loja certa.

## Limites honestos

Fonte pública mostra existência e sinais, não mostra mix atual,
intenção de revenda nem abertura para novo fornecedor. Telefone público
não é consentimento. Revisão humana antes de qualquer abordagem.

## Camadas

- Operacional, privada: dados reais de prospecção, nunca públicos.
- Pública, de demonstração: dataset fictício desde o início, como o
  `lojas_exemplo.csv` deste repositório.

## Rodar a demonstração

```bash
python3 pipeline.py
```

Gera `territorio.db` (SQLite), `fila_priorizada.csv` e
`relatorio_medicao.json`.
