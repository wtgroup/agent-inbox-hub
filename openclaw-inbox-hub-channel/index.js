// OpenClaw Hub Channel Plugin — entry point for openclaw plugins install
// Uses openclaw/plugin-sdk standard imports (works for external plugins)
import { defineBundledChannelEntry } from 'openclaw/plugin-sdk/channel-entry-contract';
import { setHubRuntime, hubPlugin } from './api.js';

const hubChannelEntry = defineBundledChannelEntry({
    id: 'inbox_hub',
    name: 'Inbox Hub',
    description: 'Inbox Hub channel plugin for OpenClaw',
    importMetaUrl: import.meta.url,
    plugin: {
        specifier: './api.js',
        exportName: 'hubPlugin'
    },
    runtime: {
        specifier: './api.js',
        exportName: 'setHubRuntime'
    }
});

export { hubChannelEntry as default, setHubRuntime, hubPlugin };
