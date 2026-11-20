window.studyhackEvidence = {
  "paper": {
    "title": "Attention Is All You Need",
    "arxiv": "https://arxiv.org/abs/1706.03762v7",
    "pdf": "https://arxiv.org/pdf/1706.03762v7"
  },
  "reader": [
    {
      "id": "section-11",
      "page": 1,
      "original": "The dominant sequence transduction models are based on complex recurrent or convolutional neural networks that include an encoder and a decoder. The best performing models also connect the encoder and decoder through an attention mechanism. We propose a new simple network architecture, the Transformer, based solely on attention mechanisms, dispensing with recurrence and convolutions entirely. Experiments on two machine translation tasks show these models to be superior in quality while being more parallelizable and requiring significantly less time to train. Our model achieves 28.4 BLEU on the WMT 2014 English to-German translation task, improving over the existing best results, including ensembles, by over 2 BLEU. On the WMT 2014 English-to-French translation task, our model establishes a new single-model state-of-the-art BLEU score of 41.8 after training for 3.5 days on eight GPUs, a small fraction of the training costs of the best models from the literature. We show that the Transformer generalizes well to other tasks by applying it successfully to English constituency parsing both with large and limited training data.",
      "translation": "主流的序列转导模型基于复杂的循环或卷积神经网络，包含一个编码器和一个解码器。性能最好的模型还通过注意力机制把编码器和解码器连接起来。我们提出一种新的简单网络架构 Transformer，它完全基于注意力机制，彻底舍弃了循环和卷积。在两个机器翻译任务上的实验表明，这类模型质量更好，同时更易并行，训练时间也明显更短。我们的模型在 WMT 2014 英德翻译任务上取得 28.4 BLEU，比包括集成模型在内的现有最好结果高出 2 BLEU 以上。在 WMT 2014 英法翻译任务上，我们的模型在 8 块 GPU 上训练 3.5 天后，取得 41.8 的单模型最佳 BLEU，训练成本只是文献中最好模型的一小部分。我们还把 Transformer 成功用于英语成分句法分析，无论训练数据多还是少都表现良好，说明它能很好地泛化到其他任务。"
    },
    {
      "id": "section-18",
      "page": 2,
      "original": "Recurrent neural networks, long short-term memory [13] and gated recurrent [7] neural networks in particular, have been firmly established as state of the art approaches in sequence modeling and transduction problems such as language modeling and machine translation [35, 2, 5]. Numerous efforts have since continued to push the boundaries of recurrent language models and encoder-decoder architectures [38, 24, 15].",
      "translation": "循环神经网络，尤其是长短期记忆 [13] 和门控循环 [7] 神经网络，已经确立为序列建模和转导问题（如语言建模和机器翻译）上的最先进方法 [35, 2, 5]。此后，大量工作持续推进循环语言模型和编码器-解码器架构的边界 [38, 24, 15]。"
    },
    {
      "id": "section-19",
      "page": 2,
      "original": "Recurrent models typically factor computation along the symbol positions of the input and output sequences. Aligning the positions to steps in computation time, they generate a sequence of hidden states $h _ { t } ,$ as a function of the previous hidden state $h _ { t - 1 }$ and the input for position t. This inherently sequential nature precludes parallelization within training examples, which becomes critical at longer sequence lengths, as memory constraints limit batching across examples. Recent work has achieved significant improvements in computational efficiency through factorization tricks [21] and conditional computation [32], while also improving model performance in case of the latter. The fundamental constraint of sequential computation, however, remains.",
      "translation": "循环模型通常沿输入和输出序列的符号位置分解计算。它把位置与计算时间步对齐，生成一串隐藏状态 $h _ { t }$，每个状态由前一个隐藏状态 $h _ { t - 1 }$ 和位置 t 的输入决定。这种固有的顺序性使同一训练样本内部无法并行；序列越长，问题越严重，因为内存限制了跨样本的批处理。近期工作通过分解技巧 [21] 和条件计算 [32] 显著提升了计算效率，后者还提升了模型性能。但顺序计算这一根本约束仍然存在。"
    },
    {
      "id": "section-23",
      "page": 2,
      "original": "The goal of reducing sequential computation also forms the foundation of the Extended Neural GPU [16], ByteNet [18] and ConvS2S [9], all of which use convolutional neural networks as basic building block, computing hidden representations in parallel for all input and output positions. In these models, the number of operations required to relate signals from two arbitrary input or output positions grows in the distance between positions, linearly for ConvS2S and logarithmically for ByteNet. This makes it more difficult to learn dependencies between distant positions [12]. In the Transformer this is reduced to a constant number of operations, albeit at the cost of reduced effective resolution due to averaging attention-weighted positions, an effect we counteract with Multi-Head Attention as described in section 3.2.",
      "translation": "减少顺序计算这一目标，同样是 Extended Neural GPU [16]、ByteNet [18] 和 ConvS2S [9] 的出发点，它们都以卷积神经网络为基本构件，对所有输入和输出位置并行计算隐藏表示。在这些模型中，关联任意两个输入或输出位置所需的操作数随两者距离增长：ConvS2S 线性增长，ByteNet 对数增长。这使得学习远距离位置之间的依赖更加困难 [12]。在 Transformer 中，这一操作数降为常数，代价是对注意力加权的位置做平均会降低有效分辨率；我们用 3.2 节介绍的多头注意力来抵消这种影响。"
    },
    {
      "id": "section-26",
      "page": 2,
      "original": "To the best of our knowledge, however, the Transformer is the first transduction model relying entirely on self-attention to compute representations of its input and output without using sequencealigned RNNs or convolution. In the following sections, we will describe the Transformer, motivate self-attention and discuss its advantages over models such as [17, 18] and [9].",
      "translation": "然而据我们所知，Transformer 是第一个完全依靠自注意力来计算输入和输出表示、不使用序列对齐的 RNN 或卷积的转导模型。接下来几节将介绍 Transformer，说明使用自注意力的动机，并讨论它相对于 [17, 18] 和 [9] 等模型的优势。"
    },
    {
      "id": "section-41",
      "page": 4,
      "original": "We call our particular attention \"Scaled Dot-Product Attention\" (Figure 2). The input consists of queries and keys of dimension $d _ { k }$ , and values of dimension $d _ { v }$ . We compute the dot products of the query with all keys, divide each by $\\sqrt { d _ { k } }$ , and apply a softmax function to obtain the weights on the values.",
      "translation": "我们把这种注意力称为“缩放点积注意力”（图 2）。输入包括维度为 $d _ { k }$ 的查询和键，以及维度为 $d _ { v }$ 的值。我们计算查询与所有键的点积，各除以 $\\sqrt { d _ { k } }$，再用 softmax 函数得到值上的权重。"
    }
  ],
  "qa": [
    {
      "id": "question-1",
      "text": "Transformer 为什么能并行训练？自回归解码（auto-regressive）是否也完全并行？请引用论文原文并给出页码，区分作者陈述与模型推断。",
      "scope": "整篇",
      "statements": [
        {
          "text": "【作者陈述】Transformer 避免循环结构，完全依赖注意力建立输入与输出之间的全局依赖；作者明确称这带来了“显著更多的并行化”，而非“所有计算完全并行”。原文位于论文第 2 页。",
          "inference": false,
          "citations": [
            {
              "page": 2,
              "quote": "In this work we propose the Transformer, a model architecture eschewing recurrence and instead relying entirely on an attention mechanism to draw global dependencies between input and output. The Transformer allows for significantly more parallelization and can reach a new state of the art in translation quality after being trained for as little as twelve hours on eight P100 GPUs."
            }
          ]
        },
        {
          "text": "【作者陈述】编码器和解码器均使用堆叠的自注意力与逐位置全连接层；解码器通过掩蔽 softmax 输入中的非法连接，使每个位置只能关注自身及之前的位置，维持自回归性质。见论文第 3、5 页。",
          "inference": false,
          "citations": [
            {
              "page": 3,
              "quote": "The Transformer follows this overall architecture using stacked self-attention and point-wise, fully connected layers for both the encoder and decoder, shown in the left and right halves of Figure 1, respectively."
            },
            {
              "page": 5,
              "quote": "We need to prevent leftward information flow in the decoder to preserve the auto-regressive property. We implement this inside of scaled dot-product attention by masking out (setting to −∞) all values in the input of the softmax which correspond to illegal connections."
            }
          ]
        },
        {
          "text": "【模型推断／机制解释】训练时，若完整目标序列已知，可把右移后的目标序列同时作为解码器输入，用因果掩码同时计算各目标位置的预测与损失，无需等待前一个位置实际生成结果。自注意力可按矩阵运算并行处理位置，逐位置前馈层也可并行处理位置；但层与层仍有先后依赖。这解释了“能并行训练”，不等于整个网络无顺序依赖。所给原文片段未直接描述右移输入或这一训练流程。",
          "inference": true,
          "citations": []
        },
        {
          "text": "【作者陈述】自回归生成不是跨输出时间步完全并行：作者明确写道，解码器一次生成一个元素，并在生成下一个元素时使用此前已生成的符号。见论文第 2 页。",
          "inference": false,
          "citations": [
            {
              "page": 2,
              "quote": "Given z, the decoder then generates an output sequence (y1, ..., ym) of symbols one element at a time. At each step the model is auto-regressive [10], consuming the previously generated symbols as additional input when generating the next."
            }
          ]
        },
        {
          "text": "【模型推断／结论】应区分“训练时并行计算多个位置的条件预测”和“推理时依次产生未知 token”：前者利用已知目标前缀并以掩码防止偷看未来，后者必须等待实际生成的前缀。因此，标准自回归解码不能把同一序列的所有输出时间步完全并行生成，但单步内部的注意力等计算仍可并行。",
          "inference": true,
          "citations": []
        }
      ]
    },
    {
      "id": "question-2",
      "text": "只解释所选原文中 self-attention 的定义：它关联的是什么位置，目的是什么？请引用这段原文，不扩展到文中未说明的机制。",
      "scope": "选区",
      "statements": [
        {
          "text": "Self-attention（自注意力，也称 intra-attention）关联的是同一个序列中的不同位置，目的是计算该序列的表示。",
          "inference": false,
          "citations": [
            {
              "page": 2,
              "quote": "Self-attention, sometimes called intra-attention is an attention mechanism relating different positions of a single sequence in order to compute a representation of the sequence."
            }
          ]
        }
      ]
    }
  ],
  "glossary": [
    {
      "zh": "缩放点积注意力",
      "def": "先算查询和键的点积，除以 √d_k 缩放，再经 softmax 得到权重，对值加权求和。"
    },
    {
      "zh": "点积注意力",
      "def": "用查询和键的点积衡量相关程度的注意力，计算快，可以直接用矩阵乘法实现。"
    },
    {
      "zh": "加性注意力",
      "def": "用一个单隐藏层的前馈网络计算查询与键的相关程度，来自 Bahdanau 等人 [2]。"
    },
    {
      "zh": "多头注意力",
      "def": "把查询、键、值投影成 h 组分别做注意力，再拼接起来，让模型同时关注不同子空间的信息。"
    },
    {
      "zh": "自注意力",
      "def": "同一个序列内部的注意力：每个位置都去关注本序列的所有位置，用来计算这个序列的表示。"
    },
    {
      "zh": "注意力机制",
      "def": "处理某个位置时，按相关程度给其他位置分配权重并加权汇总的方法。"
    }
  ]
};
