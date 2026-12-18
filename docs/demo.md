# Five-minute Post Checker demo

Before presenting, open a terminal at the repository root. Use Docker Compose v2, Python 3 and Make. Keep ports 8000, 8001 and 8501 free. Allow time for the first image build and CPU warm-up. For real inference, bring the complete local directories `artifacts/bundles/bundle-2026-12-18-b/` and `artifacts/pretrained/clip/`. CLIP needs its local PyTorch checkpoint and processor files. Run the following command and wait for the ready message.

```sh
make demo-real
```

Open [Post Checker](http://localhost:8501). Check both green service indicators and **Real inference**. The ML container seeds its own temporary registry with B as the only champion. Both artifact mounts are read-only. No promotion runs against the primary registry.

| Time | Demonstration |
| --- | --- |
| 0:00–1:00 | Open **Check a Post**. Click **Try sample** to fill the lake image and caption. Select **Analyze Post**. Explain that moderation uploads the image, submits the post and reads back a case. |
| 1:00–2:00 | Read the decision and the policy threshold. Point out the four uncalibrated scores, case ID, request duration and bundle B. Open **Technical details** and show the `fusion-` tags. The sample triggered review in rehearsal despite its benign content. The experimental model needs human oversight. |
| 2:00–3:00 | If the lake is flagged, choose **Incorrect**, set **Correct action** to **Allow** and add a short comment. Submit once. Open **Moderation History**, filter by the original decision and select the same case ID. Check the feedback status. Feedback is recorded separately from the original decision. |
| 3:00–4:15 | Open **ML Experiments**. Compare default and tuned thresholds on **Validation**, then switch to **Held-out test**. Macro F1 was 0.1984 for standard TF-IDF and 0.1872 for fresh BERT. Show the low positive counts, proxy labels and zero normalized overlap. **Original T8** uses a different validation split. |
| 4:15–5:00 | Open **Model Lifecycle**. Show the isolated champion and its historical text metrics. Explain that drift detection and candidate review are separate offline steps. This dashboard has read-only registry access. |

If the CPU is busy, let warm-up finish and close other heavy applications. A 504 triggers one automatic retry. Reuse **Analyze Post** with unchanged inputs for another attempt. Check `make demo-logs` for persistent failures. If the checkpoints are unavailable, explicitly run `make demo-stub`, refresh the page and identify the deterministic scores to the audience.

After the presentation, `make demo-down` stops the stack and retains demo cases and uploads. See the [setup guide](../README.md#dashboard-demo) for local frontend configuration.
