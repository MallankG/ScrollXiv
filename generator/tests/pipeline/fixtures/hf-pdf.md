---

# Fast Inference from Transformers via Speculative Decoding

---

Yaniv Leviathan <sup>\*1</sup> Matan Kalman <sup>\*1</sup> Yossi Matias <sup>1</sup>

## Abstract

Inference from large autoregressive models like Transformers is slow - decoding  $K$  tokens takes  $K$  serial runs of the model.

## 1. Introduction

Large autoregressive models, notably large Transformers (Vaswani et al., 2017), are much more capable than smaller models, as is evidenced countless times in recent years e.g., in the text or image domains, like GPT-3 (Brown et al., 2020), LaMDA (Thoppilan et al., 2022), Parti (Yu et al., 2022), and PaLM (Chowdhery et al., 2022).

Given the importance of large autoregressive models and specifically large Transformers, several approaches were

developed to make inference from them faster. Some approaches aim to reduce the inference cost for *all* inputs equally (e.g. Hinton et al., 2015; Jaszczur et al., 2021; Hubara et al., 2016; So et al., 2021; Shazeer, 2019). Other approaches stem from the observation that not all inference steps are born alike - some require a very large model, while others can be approximated well by more efficient models.

---

<sup>\*</sup>Equal contribution <sup>1</sup>Google Research, Mountain View, CA, USA. Correspondence to: Yaniv Leviathan <leviathan@google.com>.

Proceedings of the 40<sup>th</sup> International Conference on Machine Learning, Honolulu, Hawaii, USA. PMLR 202, 2023. Copyright 2023 by the author(s).```

[START] japan ' s benchmark bench n
[START] japan ' s benchmark nikkei 22 5
[START] japan ' s benchmark nikkei 225 index rose 22 6
[START] japan ' s benchmark nikkei 225 index rose 226 69 7 points
[START] japan ' s benchmark nikkei 225 index rose 226 69 points or 0 1
[START] japan ' s benchmark nikkei 225 index rose 226 69 points or 1 5 percent to 10 9859
[START] japan ' s benchmark nikkei 225 index rose 226 69 points or 1 5 percent to 10 989 79 7 in
[START] japan ' s benchmark nikkei 225 index rose 226 69 points or 1 5 percent to 10 989 79 in tokyo late
[START] japan ' s benchmark nikkei 225 index rose 226 69 points or 1 5 percent to 10 989 79 in late morning trading [END]

```

Figure 1. Our technique illustrated in the case of unconditional language modeling. Each line represents one iteration of the algorithm.

be accepted, while guaranteeing that the outputs from our system have the same distribution as those from the target model alone.

## 2. Speculative Decoding

### 2.1. Overview

Let  $M_p$  be the target model, inference from which we’re trying to accelerate, and  $p(x_t|x_{<t})$  the distribution we get from the model for a prefix  $x_{<t}$ . Let  $M_q$  be a more efficient approximation model for the same task, and denote by  $q(x_t|x_{<t})$  the distribution we get from the model for a prefix  $x_{<t}$ <sup>1</sup>. The core idea is to (1) use the more efficient model  $M_q$  to generate  $\gamma \in \mathbb{Z}^+$  completions (see Section 3.5 for how to optimally choose this parameter), then (2) use the target model  $M_p$  to evaluate all of the guesses and their respective probabilities from  $M_q$  in parallel, accepting all those that can lead to an identical distribution, and (3) sampling an additional token from an adjusted distribution to fix the first one that was rejected, or to add an additional one if they are all accepted. That way, each parallel run of the target model  $M_p$  will produce at least one new token (so the number of serial runs of the target model can never, even in the worst case, be larger than the simple autoregressive method), but it can potentially generate many new tokens, up to  $\gamma + 1$ , depending on how well  $M_q$  approximates  $M_p$ .

#### Algorithm 1 SpeculativeDecodingStep

---

**Inputs:**  $M_p, M_q, \text{prefix}$ .  
 ▷ **Sample  $\gamma$  guesses  $x_1, \dots, x_\gamma$  from  $M_q$  autoregressively.**  
**for**  $i = 1$  **to**  $\gamma$  **do**  
      $q_i(x) \leftarrow M_q(\text{prefix} + [x_1, \dots, x_{i-1}])$   
      $x_i \sim q_i(x)$   
**end for**  
 ▷ **Run  $M_p$  in parallel.**  
 $p_1(x), \dots, p_{\gamma+1}(x) \leftarrow M_p(\text{prefix}), \dots, M_p(\text{prefix} + [x_1, \dots, x_\gamma])$   
 ▷ **Determine the number of accepted guesses  $n$ .**  
 $r_1 \sim U(0, 1), \dots, r_\gamma \sim U(0, 1)$   
 $n \leftarrow \min(\{i - 1 \mid 1 \leq i \leq \gamma, r_i > \frac{p_i(x)}{q_i(x)}\} \cup \{\gamma\})$   
 ▷ **Adjust the distribution from  $M_p$  if needed.**  
 $p'(x) \leftarrow p_{n+1}(x)$   
**if**  $n < \gamma$  **then**  
      $p'(x) \leftarrow \text{norm}(\max(0, p_{n+1}(x) - q_{n+1}(x)))$   
**end if**  
 ▷ **Return one token from  $M_p$ , and  $n$  tokens from  $M_q$ .**  
 $t \sim p'(x)$   
**return**  $\text{prefix} + [x_1, \dots, x_n, t]$

---


<table border="1">
<thead>
<tr>
<th><math>\alpha</math></th>
<th><math>\gamma</math></th>
<th>OPERATIONS</th>
<th>SPEED</th>
</tr>
</thead>
<tbody>
<tr>
<td>0.6</td>
<td>2</td>
<td>1.53X</td>
<td>1.96X</td>
</tr>
<tr>
<td>0.7</td>
<td>3</td>
<td>1.58X</td>
<td>2.53X</td>
</tr>
</tbody>
</table>

Instead of picking a single value for  $\gamma$  based on  $\alpha$ , since the  $\beta$ s aren’t constant, we could get further improvement by predicting the value of  $\beta$  and accordingly varying the value of  $\gamma$  during the run of Algorithm 1. To get an upper bound on the additional improvement factor, assume we had an oracle for  $\gamma$ . We would then have  $E(\# \text{ generated tokens}) = \frac{1}{1-\alpha}$ . For typical values of  $c$  and  $\alpha$ , and assuming unbounded compute resources, the enhanced walltime improvement factor can be up to  $\sim 60\%$  higher than the improvement factor with a fixed  $\gamma$ . We leave exploring this for future work<sup>4</sup>.

<sup>4</sup>The above bound assumes that we still run  $M_p$  to verify the oracle’s predictions. If we skip those verifications the bound doesn’t hold and we would get a substantial additional improvement.

Figure 4. The speedup factor and the increase in number of arithmetic operations as a function of  $\alpha$  for various values of  $\gamma$ .


## 5. Related work

The efficiency of inference from large models was studied extensively (Dehghani et al., 2021). Many approaches aim to speed up inference from large models in general, and autoregressive models like Transformers in particular.
