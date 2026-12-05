"""PyTorch 神经网络模型：CRF、字符级 BiLSTM-CRF、神经关系分类器。"""
from typing import List

import torch
import torch.nn as nn
from torch.nn.utils.rnn import pack_padded_sequence, pad_packed_sequence


class CRF(nn.Module):
    """条件随机场：可学习转移矩阵 + 真实前向 NLL + Viterbi 解码。"""

    def __init__(self, num_tags: int):
        super().__init__()
        self.num_tags = num_tags
        self.transitions = nn.Parameter(torch.empty(num_tags, num_tags))
        self.start_transitions = nn.Parameter(torch.empty(num_tags))
        self.end_transitions = nn.Parameter(torch.empty(num_tags))
        nn.init.uniform_(self.transitions, -0.1, 0.1)
        nn.init.uniform_(self.start_transitions, -0.1, 0.1)
        nn.init.uniform_(self.end_transitions, -0.1, 0.1)

    def _compute_score(self, emissions: torch.Tensor, tags: torch.Tensor,
                       mask: torch.Tensor) -> torch.Tensor:
        """gold 标签序列的得分（含起止转移与 mask）。"""
        batch_size, seq_len, _ = emissions.shape
        batch_idx = torch.arange(batch_size, device=emissions.device)

        score = self.start_transitions[tags[:, 0]]
        score = score + emissions[batch_idx, 0, tags[:, 0]]

        for t in range(1, seq_len):
            step_mask = mask[:, t]
            score = score + self.transitions[tags[:, t - 1], tags[:, t]] * step_mask
            score = score + emissions[batch_idx, t, tags[:, t]] * step_mask

        seq_ends = mask.long().sum(dim=1) - 1
        last_tags = tags[batch_idx, seq_ends]
        score = score + self.end_transitions[last_tags]
        return score

    def _compute_normalizer(self, emissions: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        """配分函数的对数 logZ（前向算法，logsumexp 数值稳定）。"""
        seq_len = emissions.size(1)
        score = self.start_transitions + emissions[:, 0]  # [B, K]

        for t in range(1, seq_len):
            broadcast_score = score.unsqueeze(2)              # [B, K, 1]
            broadcast_emissions = emissions[:, t].unsqueeze(1)  # [B, 1, K]
            next_score = broadcast_score + self.transitions + broadcast_emissions
            next_score = torch.logsumexp(next_score, dim=1)     # [B, K]
            step_mask = mask[:, t].unsqueeze(1).bool()
            score = torch.where(step_mask, next_score, score)

        score = score + self.end_transitions
        return torch.logsumexp(score, dim=1)  # [B]

    def forward(self, emissions: torch.Tensor, tags: torch.Tensor,
                mask: torch.Tensor) -> torch.Tensor:
        """负对数似然（按 batch 平均）。emissions: [B,T,K]，tags/mask: [B,T]。"""
        mask = mask.float()
        log_numerator = self._compute_score(emissions, tags, mask)
        log_denominator = self._compute_normalizer(emissions, mask)
        return (log_denominator - log_numerator).mean()

    def decode(self, emissions: torch.Tensor, mask: torch.Tensor) -> List[List[int]]:
        """Viterbi 解码，返回每条序列的有效标签路径。"""
        batch_size, seq_len, _ = emissions.shape
        mask_bool = mask.bool()
        score = self.start_transitions + emissions[:, 0]
        history: List[torch.Tensor] = []

        for t in range(1, seq_len):
            broadcast_score = score.unsqueeze(2)
            broadcast_emissions = emissions[:, t].unsqueeze(1)
            next_score = broadcast_score + self.transitions + broadcast_emissions
            next_score, indices = next_score.max(dim=1)
            score = torch.where(mask_bool[:, t].unsqueeze(1), next_score, score)
            history.append(indices)

        score = score + self.end_transitions
        seq_ends = mask.long().sum(dim=1) - 1
        best_last_tags = score.argmax(dim=1)

        paths: List[List[int]] = []
        for i in range(batch_size):
            best_tags = [int(best_last_tags[i].item())]
            end = int(seq_ends[i].item())
            for t in range(end - 1, -1, -1):
                best_tags.append(int(history[t][i][best_tags[-1]].item()))
            best_tags.reverse()
            paths.append(best_tags)
        return paths


class BiLSTMCRF(nn.Module):
    """字符级 BiLSTM-CRF 命名实体识别模型。"""

    def __init__(self, vocab_size: int, num_tags: int, embed_dim: int = 64,
                 hidden_dim: int = 128, dropout: float = 0.3):
        super().__init__()
        self.vocab_size = vocab_size
        self.num_tags = num_tags
        self.embed_dim = embed_dim
        self.hidden_dim = hidden_dim
        self.dropout_rate = dropout

        self.embedding = nn.Embedding(vocab_size, embed_dim, padding_idx=0)
        self.dropout = nn.Dropout(dropout)
        self.lstm = nn.LSTM(
            input_size=embed_dim,
            hidden_size=hidden_dim,
            num_layers=1,
            bidirectional=True,
            batch_first=True,
        )
        self.hidden2tag = nn.Linear(hidden_dim * 2, num_tags)
        self.crf = CRF(num_tags)

    def _encode(self, seqs: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        """embedding → dropout → BiLSTM，返回 [B,T,2H]（padding 位置为 0）。"""
        emb = self.dropout(self.embedding(seqs))
        lengths = mask.sum(dim=1).long().clamp(min=1).cpu()
        packed = pack_padded_sequence(emb, lengths, batch_first=True, enforce_sorted=False)
        packed_out, _ = self.lstm(packed)
        out, _ = pad_packed_sequence(packed_out, batch_first=True, total_length=seqs.size(1))
        return out * mask.unsqueeze(-1)

    def emission_logits(self, seqs: torch.Tensor, mask: torch.Tensor) -> torch.Tensor:
        """发射分数（线性层输出），padding 位置置 0，供置信度计算。"""
        encoded = self._encode(seqs, mask)
        emissions = self.hidden2tag(self.dropout(encoded))
        return emissions * mask.unsqueeze(-1)

    def forward(self, seqs: torch.Tensor, tags: torch.Tensor,
                mask: torch.Tensor) -> torch.Tensor:
        emissions = self.emission_logits(seqs, mask)
        return self.crf(emissions, tags, mask)

    def decode(self, seqs: torch.Tensor, mask: torch.Tensor) -> List[List[int]]:
        emissions = self.emission_logits(seqs, mask)
        return self.crf.decode(emissions, mask)


class RelationClassifier(nn.Module):
    """神经关系分类器：BiLSTM 句子编码 + 头尾 span 均值池化 + 类型/距离特征 → MLP。"""

    def __init__(self, char_vocab_size: int, num_types: int, num_rel_labels: int,
                 embed_dim: int = 64, hidden_dim: int = 128, dropout: float = 0.3,
                 num_dist_buckets: int = 21):
        super().__init__()
        self.char_vocab_size = char_vocab_size
        self.num_types = num_types
        self.num_rel_labels = num_rel_labels
        self.embed_dim = embed_dim
        self.hidden_dim = hidden_dim
        self.num_dist_buckets = num_dist_buckets

        self.char_embedding = nn.Embedding(char_vocab_size, embed_dim, padding_idx=0)
        self.dropout = nn.Dropout(dropout)
        self.lstm = nn.LSTM(
            input_size=embed_dim,
            hidden_size=hidden_dim,
            num_layers=1,
            bidirectional=True,
            batch_first=True,
        )
        self.type_embedding = nn.Embedding(num_types, embed_dim)
        self.dist_embedding = nn.Embedding(num_dist_buckets, embed_dim)
        feature_dim = hidden_dim * 4 + embed_dim * 3
        self.mlp = nn.Sequential(
            nn.Linear(feature_dim, hidden_dim),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim, num_rel_labels),
        )

    @staticmethod
    def _pool_span(encoded: torch.Tensor, starts: torch.Tensor,
                   ends: torch.Tensor) -> torch.Tensor:
        """对 [start, end) 内的隐状态做均值池化。"""
        seq_len = encoded.size(1)
        positions = torch.arange(seq_len, device=encoded.device).unsqueeze(0)
        span_mask = (positions >= starts.unsqueeze(1)) & (positions < ends.unsqueeze(1))
        weights = span_mask.float().unsqueeze(-1)
        pooled = (encoded * weights).sum(dim=1)
        denom = weights.sum(dim=1).clamp(min=1.0)
        return pooled / denom

    def forward(self, seqs: torch.Tensor, head_start: torch.Tensor, head_end: torch.Tensor,
                tail_start: torch.Tensor, tail_end: torch.Tensor, head_type: torch.Tensor,
                tail_type: torch.Tensor, dist_bucket: torch.Tensor) -> torch.Tensor:
        mask = (seqs != 0).float()
        emb = self.dropout(self.char_embedding(seqs))
        lengths = mask.sum(dim=1).long().clamp(min=1).cpu()
        packed = pack_padded_sequence(emb, lengths, batch_first=True, enforce_sorted=False)
        packed_out, _ = self.lstm(packed)
        encoded, _ = pad_packed_sequence(packed_out, batch_first=True, total_length=seqs.size(1))
        encoded = encoded * mask.unsqueeze(-1)

        head_vec = self._pool_span(encoded, head_start, head_end)
        tail_vec = self._pool_span(encoded, tail_start, tail_end)
        head_type_vec = self.type_embedding(head_type)
        tail_type_vec = self.type_embedding(tail_type)
        dist_vec = self.dist_embedding(dist_bucket.clamp(0, self.num_dist_buckets - 1))

        features = torch.cat([head_vec, tail_vec, head_type_vec, tail_type_vec, dist_vec], dim=-1)
        return self.mlp(features)
