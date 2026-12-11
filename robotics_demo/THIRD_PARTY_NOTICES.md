# Third-party components and provenance

No pretrained model weights, simulator assets, dataset videos or third-party package source distributions are included here.

- LIBERO integration uses the installed [HF LIBERO package](https://github.com/huggingface/lerobot) and its upstream LIBERO/robosuite/MuJoCo dependencies. Respect their respective licenses when installing or redistributing them.
- Grounding DINO model: [IDEA-Research/grounding-dino-tiny](https://huggingface.co/IDEA-Research/grounding-dino-tiny).
- SAM model: [facebook/sam2.1-hiera-small](https://huggingface.co/facebook/sam2.1-hiera-small). Model licenses and model cards apply to separately downloaded weights.
- `skill_evolution/deps/perception_gdino.py` preserves this project's existing NOR-183 perception wrapper and its source header. It invokes installed Transformers model/processor APIs; it is not Waddle source code.
- Waddle's public [introduction](https://www.waddlelabs.ai/research/introducing-waddle) and [stack explanation](https://www.waddlelabs.ai/developers/waddle-stack) informed the primitive → skill → program architecture. Their internal implementation is not reproduced or distributed here.
- Qwen API pricing/settings reference: [official Qwen4-Max documentation](https://www.alibabacloud.com/help/en/model-studio/qwen4-max).
