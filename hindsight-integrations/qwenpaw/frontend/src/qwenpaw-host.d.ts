// The parts of the console's plugin API this form uses.
declare global {
  interface Window {
    QwenPaw: {
      host: {
        React: typeof import("react");
        antd: Record<string, any>;
        useLocale?: () => string;
      };
      memoryBackends: {
        register(
          pluginId: string,
          backend: {
            id: string;
            label: string;
            configPath: readonly string[];
            tabKey: string;
            ConfigComponent: () => unknown;
          },
        ): unknown;
      };
    };
  }
}

export {};
