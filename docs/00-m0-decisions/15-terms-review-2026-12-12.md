# Provider terms review, 12 December 2026

Reviewed by: ChatGPT, the project reviewer, under a delegation of approval authority from the owner dated 12 December 2026. The owner's message that day is held with the main agent and is not reproduced here because this repository is public. The delegation covers milestone and gate approvals, including this review. It does not cover spending: any purchase, quota increase or paid capacity remains the owner's decision.

Terms pages read on 12 December 2026.

## groq

Terms: https://console.groq.com/docs/legal/services-agreement, read 2026-12-12.
Data handling: https://console.groq.com/docs/your-data, read 2026-12-12.

Training, section 4.2, quoted: "Groq does not access, use, store, or retain Inputs or Outputs except as necessary to provide the Cloud Services, in accordance with the Customer's permission or instruction, comply with applicable law, ensure the reliable operation of the Cloud Services, or confirm Customer's compliance with the AUP." and "For clarity, Groq is not permitted to use Inputs or Outputs for training or fine-tuning any AI Model Services or other models, unless explicitly granted permission or instructed by Customer."

Retention, quoted: "By default, Groq does not retain customer data for inference requests." Customer data is retained only when a feature requires it (batch inputs and outputs 30 days; fine-tuning data until deleted by the customer) or to protect platform reliability and investigate abuse. Zero data retention is available in Data Controls; eligibility is Groq's to grant, not a right.

Decision: reviewed, allowed for the data classes synthetic and public only. Not allowed for internal or confidential.

## openrouter

Terms: https://openrouter.ai/terms, read 2026-12-12, sections 6.1, 6.2 and 6.3.

Training: 6.1 defers to the per-model Model Terms and states that "Where possible, OpenRouter has opted out of model training with the Models it uses", while also stating that OpenRouter "is not liable for errors or misrepresentations made in any Model Terms". The two pinned models' pages (openrouter.ai/meta/muse-ember-1.1:free and openrouter.ai/google/gemma-4-31b-it:free, read 2026-12-12) carry no model-level training or retention statement. They list the serving providers with a privacy indicator per provider; on Muse Ember 1.1 those read Safety Retention for Google Vertex and Logs for Meta. The per-model training position is therefore unread, and this record leaves it unread rather than closing it.

Licence: 6.1 grants a licence over User Content solely in connection with operating and providing the service. 6.2 is the exception: if prompt logging is opted into in the account, the owner grants a worldwide, perpetual, irrevocable, royalty-free right and licence, including the right to "license or sell your User Content in anonymized form".

Retention: 6.3(b) permits temporary storage for processing features; 6.3(c) states retention varies by feature. Elsewhere the terms state that "Unless explicitly opted in to prompt logging, we do not store your Inputs after categorizing them".

Decision: reviewed, allowed for the data classes synthetic and public only, on the account state recorded below and one limit.

The account toggles were read on 2026-12-12: free endpoints that train on request data ON, paid endpoints that train on request data OFF, free endpoints that publish prompts OFF, the one percent data discount OFF.

1. Free-endpoint models may therefore retain and train on prompts and completions. The licence 6.1 and 6.2 describe is accepted for that traffic because the data class is synthetic and public only.
2. No internal or confidential data class may reach this provider. The unread per-model position is acceptable only because the data that may be sent carries no confidentiality interest, so the egress allowlist has to keep every other class away, and the terms gate's data-class check is what enforces it.

An earlier draft of this record made the first condition "prompt logging stays off in the account". That named a control the account does not have under that name, so it was a condition nobody could check and a row that claimed it had been met. The toggles above are the controls that exist, and their states are what this approval rests on.

## What this review does not cover

It does not read the pinned models' Model Terms in full, because the pages state none; if either page starts stating terms, this review is stale and must be redone. It records the four account toggles as they were read on 2026-12-12 and does not check them again; a change to any of them makes this approval stale. It does not authorise spending.

## Effect on the gate

Both rows move from draft to reviewed for the data classes named above. The terms gate's refusal lifts for these two providers for synthetic and public calls. A confidential call remains refused, by the data-class check rather than by the terms check, and that refusal must not be relaxed on the strength of this review.
