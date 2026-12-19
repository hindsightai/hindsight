const React = window.QwenPaw.host.React;
const { Card, Form, Input, InputNumber, Select, Switch } = window.QwenPaw.host.antd;
const root = ["memory_backend_configs", "hindsight"];

const en = {
  title: "Hindsight Memory",
  url: "Server URL",
  urlHelp: "Hindsight Cloud, or the address of your own server",
  invalidUrl: "Enter a valid http or https address",
  key: "API key",
  keyHelp: "Required for Hindsight Cloud",
  bank: "Memory bank",
  bankHelp: "Leave empty to give each Agent its own bank: qwenpaw-<agent id>",
  recall: "Recall memories before each reply",
  retain: "Save conversations",
  maxResults: "Maximum memories per search",
  budget: "Recall depth",
  low: "Low (fastest)",
  mid: "Medium",
  high: "High (most thorough)",
  maxTokens: "Recall token limit",
  timeout: "Request timeout (seconds)",
};

const zh: typeof en = {
  title: "Hindsight 记忆",
  url: "服务地址",
  urlHelp: "Hindsight Cloud，或你自建服务器的地址",
  invalidUrl: "请输入有效的 http 或 https 地址",
  key: "API Key",
  keyHelp: "使用 Hindsight Cloud 时必填",
  bank: "记忆库",
  bankHelp: "留空则每个 Agent 使用独立记忆库：qwenpaw-<agent id>",
  recall: "每次回复前召回记忆",
  retain: "保存对话",
  maxResults: "每次搜索的最多记忆条数",
  budget: "召回深度",
  low: "低（最快）",
  mid: "中",
  high: "高（最全面）",
  maxTokens: "召回 Token 上限",
  timeout: "请求超时（秒）",
};

// antd's "url" rule needs a dotted host name, so it rejects addresses like http://hindsight:8888.
function isHttpUrl(value: string): boolean {
  try {
    return /^https?:\/\//i.test(value) && Boolean(new URL(value).hostname);
  } catch {
    return false;
  }
}

function HindsightConfigCard() {
  const locale = (window.QwenPaw.host.useLocale?.() || "en").toLowerCase();
  const text = locale.startsWith("zh") ? zh : en;
  return (
    <Card title={text.title}>
      <Form.Item
        name={[...root, "base_url"]}
        label={text.url}
        extra={text.urlHelp}
        initialValue="https://api.hindsight.ai"
        rules={[
          { required: true },
          {
            validator: async (_: unknown, value?: string) => {
              if (value && !isHttpUrl(value.trim())) throw new Error(text.invalidUrl);
            },
          },
        ]}
      >
        <Input placeholder="https://api.hindsight.ai" />
      </Form.Item>
      <Form.Item name={[...root, "api_key"]} label={text.key} extra={text.keyHelp}>
        <Input.Password autoComplete="new-password" />
      </Form.Item>
      <Form.Item name={[...root, "bank_id"]} label={text.bank} extra={text.bankHelp}>
        <Input />
      </Form.Item>
      <Form.Item
        name={[...root, "auto_recall"]}
        label={text.recall}
        valuePropName="checked"
        initialValue={true}
      >
        <Switch />
      </Form.Item>
      <Form.Item
        name={[...root, "auto_retain"]}
        label={text.retain}
        valuePropName="checked"
        initialValue={true}
      >
        <Switch />
      </Form.Item>
      <Form.Item name={[...root, "max_results"]} label={text.maxResults} initialValue={10}>
        <InputNumber min={1} max={50} style={{ width: "100%" }} />
      </Form.Item>
      <Form.Item name={[...root, "recall_budget"]} label={text.budget} initialValue="mid">
        <Select
          options={[
            { value: "low", label: text.low },
            { value: "mid", label: text.mid },
            { value: "high", label: text.high },
          ]}
        />
      </Form.Item>
      <Form.Item name={[...root, "recall_max_tokens"]} label={text.maxTokens} initialValue={1024}>
        <InputNumber min={64} max={32000} style={{ width: "100%" }} />
      </Form.Item>
      <Form.Item name={[...root, "request_timeout"]} label={text.timeout} initialValue={15}>
        <InputNumber min={1} max={300} style={{ width: "100%" }} />
      </Form.Item>
    </Card>
  );
}

window.QwenPaw.memoryBackends.register("memory-hindsight", {
  id: "hindsight",
  label: "Hindsight",
  configPath: root,
  tabKey: "hindsightMemory",
  ConfigComponent: HindsightConfigCard,
});
