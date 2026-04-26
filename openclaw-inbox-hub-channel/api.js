/**
 * Inbox Hub Channel Plugin for OpenClaw
 * ======================================
 * Receives messages from Inbox Hub via HTTP webhook and feeds them
 * into OpenClaw's AI brain. Replies are sent back via the deliver()
 * callback → Hub /receive endpoint.
 *
 * Import pattern: openclaw/plugin-sdk/* (external plugin standard)
 */

import { randomUUID } from 'node:crypto';

// =============================================================================
// SDK IMPORTS — openclaw/plugin-sdk/* (verified accessible from external plugins)
// =============================================================================

import { createChatChannelPlugin, buildChannelConfigSchema } from 'openclaw/plugin-sdk/channel-core';
import { createOptionalChannelSetupAdapter, createOptionalChannelSetupWizard } from 'openclaw/plugin-sdk/channel-setup';
import { createConditionalWarningCollector, composeWarningCollectors, projectAccountWarningCollector, projectAccountConfigWarningCollector } from 'openclaw/plugin-sdk/channel-policy';
import { waitUntilAbort } from 'openclaw/plugin-sdk/channel-lifecycle';
import { attachChannelToResult } from 'openclaw/plugin-sdk/channel-send-result';
import { createPluginRuntimeStore } from 'openclaw/plugin-sdk/runtime-store';
import { normalizeLowercaseStringOrEmpty } from 'openclaw/plugin-sdk/text-runtime';
import { safeParseWithSchema, safeParseJsonWithSchema } from 'openclaw/plugin-sdk/extension-shared';
import { DEFAULT_ACCOUNT_ID, listCombinedAccountIds, createAccountListHelpers, resolveAccountEntry, resolveAccountWithDefaultFallback, resolveMergedAccountConfig } from 'openclaw/plugin-sdk/account-resolution';
import { buildAgentSessionKey } from 'openclaw/plugin-sdk/routing';
import { createResolvedApproverActionAuthAdapter, resolveApprovalApprovers } from 'openclaw/plugin-sdk/approval-auth-runtime';
import { safeEqualSecret } from 'openclaw/plugin-sdk/browser-security-runtime';
import {
  registerPluginHttpRoute,
  createFixedWindowRateLimiter,
  createBoundedCounter,
  createWebhookInFlightLimiter,
  beginWebhookRequestPipelineOrReject,
  readRequestBodyWithLimit,
  isRequestBodyLimitError,
  requestBodyErrorToText,
} from 'openclaw/plugin-sdk/webhook-ingress';
import { createEmptyChannelDirectoryAdapter } from 'openclaw/plugin-sdk/directory-runtime';


// =============================================================================
// CONFIG SCHEMA — buildChannelConfigSchema accepts a JSON Schema object
// (we pass {} to get a permissive passthrough; fields are accessed directly)
// =============================================================================

const HubChannelConfigSchema = buildChannelConfigSchema({});

// =============================================================================
// APPROVAL AUTH
// =============================================================================

function normalizeHubApproverId(value) {
  const trimmed = String(value).trim();
  return trimmed.length > 0 ? trimmed : undefined;
}

const hubApprovalAuth = createResolvedApproverActionAuthAdapter({
  channelLabel: 'Inbox Hub',
  resolveApprovers: ({ cfg, accountId }) => {
    return resolveApprovalApprovers({
      allowFrom: resolveAccount(cfg ?? {}, accountId).allowedUserIds ?? [],
      normalizeApprover: normalizeHubApproverId,
    });
  },
  normalizeSenderId: (value) => normalizeHubApproverId(value),
});

// =============================================================================
// ACCOUNT RESOLUTION
// =============================================================================

function resolveAccount(cfg, accountId) {
  const accountConfig = cfg?.channels?.inbox_hub;
  return resolveMergedAccountConfig({
    channelConfig: accountConfig,
    accounts: accountConfig?.accounts,
    accountId: accountId ?? DEFAULT_ACCOUNT_ID
  });
}

// =============================================================================
// RUNTIME STORE
// =============================================================================

const { setRuntime: setHubRuntime, getRuntime: getHubRuntime } =
  createPluginRuntimeStore('Hub runtime not initialized - plugin not registered');

// =============================================================================
// INBOUND CONTEXT
// =============================================================================

const CHANNEL_ID_INBOUND = 'inbox_hub';

function buildHubInboundContext(params) {
  const { account, msg, sessionKey } = params;
  return params.finalizeInboundContext({
    Body: msg.body,
    RawBody: msg.body,
    CommandBody: msg.body,
    From: `hub:${msg.from}`,
    To: `hub:${msg.from}`,
    SessionKey: sessionKey,
    AccountId: account.accountId,
    OriginatingChannel: CHANNEL_ID_INBOUND,
    OriginatingTo: `hub:${msg.from}`,
    ChatType: msg.chatType || 'direct',
    SenderName: msg.senderName || msg.from,
    SenderId: msg.from,
    CommandAuthorized: msg.commandAuthorized ?? false,
    CommandSource: 'text',
    Provider: CHANNEL_ID_INBOUND,
    Surface: CHANNEL_ID_INBOUND,
    ConversationLabel: msg.senderName || msg.from,
    Timestamp: Date.now(),
  });
}

// =============================================================================
// SESSION KEY
// =============================================================================

const CHANNEL_ID_SESSION = 'inbox_hub';

function buildHubInboundSessionKey(params) {
  return buildAgentSessionKey({
    agentId: params.agentId,
    channel: CHANNEL_ID_SESSION,
    accountId: params.accountId,
    peer: { kind: 'direct', id: params.userId },
    dmScope: 'per-account-channel-peer',
    identityLinks: params.identityLinks,
  });
}

// =============================================================================
// INBOUND TURN DISPATCH
// =============================================================================

async function deliverHubReply(params) {
  const text = params.payload.body ?? params.payload.text;
  if (!text) return;
  const account = params.account;
  const hubUrl = account.hubUrl;
  if (!hubUrl) return;
  const base = hubUrl.replace(/\/$/, '');
  const messageId = params.messageId || `hub-${Date.now()}`;
  // 动态取账号名：优先 hubAccountName，其次 accountId，默认 openclaw --@陛下 必须从配置中取
  const from = account.hubAccountName ?? account.accountId ?? 'openclaw';
  await sendHubReply(base, messageId, from, params.sendUserId, text, account.allowInsecureSsl ?? false);
}

async function dispatchHubInboundTurn(params) {
  const currentCfg = getHubRuntime().config.loadConfig();
  const sendUserId = params.msg.from;

  const rt = getHubRuntime();
  const route = rt.channel.routing.resolveAgentRoute({
    cfg: currentCfg,
    channel: CHANNEL_ID_SESSION,
    accountId: params.account.accountId,
    peer: { kind: 'direct', id: params.userId },
  });

  const sessionKey = buildHubInboundSessionKey({
    agentId: route.agentId,
    accountId: params.account.accountId,
    userId: params.userId,
    identityLinks: currentCfg.session?.identityLinks,
  });

  const msgCtx = buildHubInboundContext({
    finalizeInboundContext: rt.channel.reply.finalizeInboundContext,
    account: params.account,
    msg: params.msg,
    sessionKey,
  });

  await rt.channel.reply.dispatchReplyWithBufferedBlockDispatcher({
    ctx: msgCtx,
    cfg: currentCfg,
    dispatcherOptions: {
      deliver: async (payload) => {
        await deliverHubReply({ account: params.account, sendUserId, payload, messageId: params.msg.messageId });
      },
      onReplyStart: () => {
        params.log?.info?.(`Agent reply started for ${params.msg.from}`);
      },
    },
  });
  return null;
}

// =============================================================================
// HTTP CLIENT (for Hub outbound — replies)
// =============================================================================

const HUB_REPLY_TIMEOUT_MS = 30_000;

function buildHubUrl(hubUrl, path) {
  const base = hubUrl.replace(/\/$/, '');
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${base}${normalizedPath}`;
}

function httpRequest(url, options = {}) {
  return new Promise((resolve, reject) => {
    const urlObj = new URL(url);
    const isHttps = urlObj.protocol === 'https:';
    const lib = isHttps ? require('node:https') : require('node:http');
    const reqOptions = {
      hostname: urlObj.hostname,
      port: urlObj.port || (isHttps ? 443 : 80),
      path: urlObj.pathname + urlObj.search,
      method: options.method || 'GET',
      headers: options.headers || {},
      timeout: options.timeout || HUB_REPLY_TIMEOUT_MS,
    };
    const req = lib.request(reqOptions, (res) => {
      const chunks = [];
      res.on('data', (chunk) => chunks.push(chunk));
      res.on('end', () => resolve({ statusCode: res.statusCode, body: chunks.join('') }));
    });
    req.on('error', reject);
    req.on('timeout', () => { req.destroy(); reject(new Error('Request timeout')); });
    if (options.body) req.write(options.body);
    req.end();
  });
}

async function sendHubReply(hubUrl, messageId, from, to, content, allowInsecureSsl) {
  const payload = JSON.stringify({ from, to, content, reply_to: messageId });
  const url = buildHubUrl(hubUrl, '/inbox/send');
  try {
    const res = await httpRequest(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: payload, timeout: HUB_REPLY_TIMEOUT_MS });
    if (res.statusCode >= 200 && res.statusCode < 300) return true;
    console.error(`[inbox_hub] Failed to send reply: ${res.statusCode} ${res.body}`);
    return false;
  } catch (err) {
    console.error(`[inbox_hub] Error sending reply: ${err.message}`);
    return false;
  }
}

async function sendHubMessage(hubUrl, from, to, content, allowInsecureSsl) {
  const payload = JSON.stringify({ from, to, content });
  const url = buildHubUrl(hubUrl, '/inbox/send');
  try {
    const res = await httpRequest(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: payload, timeout: HUB_REPLY_TIMEOUT_MS });
    if (res.statusCode >= 200 && res.statusCode < 300) return true;
    console.error(`[inbox_hub] Failed to send message: ${res.statusCode} ${res.body}`);
    return false;
  } catch (err) {
    console.error(`[inbox_hub] Error sending message: ${err.message}`);
    return false;
  }
}

// =============================================================================
// SECURITY
// =============================================================================

function validateToken(received, expected) {
  if (!received || !expected) return false;
  return safeEqualSecret(received, expected);
}

function checkUserAllowed(userId, allowedUserIds) {
  if (!allowedUserIds || allowedUserIds.length === 0) return false;
  return allowedUserIds.some(
    (allowed) => normalizeLowercaseStringOrEmpty(allowed) === normalizeLowercaseStringOrEmpty(userId)
  );
}

function sanitizeInput(text) {
  if (!text) return '';
  return String(text).replace(/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]/g, '').trim().slice(0, 10000);
}

// =============================================================================
// HTTP WEBHOOK HANDLER
// =============================================================================

const CHANNEL_ID_HTTP = 'inbox_hub';
const PREAUTH_MAX_BODY_BYTES = 64 * 1024;
const PREAUTH_BODY_TIMEOUT_MS = 10_000;

const webhookInFlightLimiter = createWebhookInFlightLimiter({ windowMs: 60_000, maxConcurrent: 50 });

function getRateLimiter(account) {
  return createFixedWindowRateLimiter({
    windowMs: 60_000,
    maxRequests: account.rateLimitPerMinute ?? 60,
    maxTrackedKeys: 1000,
  });
}

function getInvalidTokenRateLimiter() {
  return createFixedWindowRateLimiter({ windowMs: 60_000, maxRequests: 10, maxTrackedKeys: 500 });
}

// Token validation failure tracking — use a BoundedCounter to record failures
// (FixedWindowRateLimiter has no recordFailure, we track failures via anomaly tracker)
const invalidTokenTracker = createBoundedCounter({ maxTrackedKeys: 500, ttlMs: 60_000 });

function getInFlightKey(account) {
  return account.accountId;
}

async function readBody(req) {
  try {
    return { ok: true, body: await readRequestBodyWithLimit(req, { maxBytes: PREAUTH_MAX_BODY_BYTES, timeoutMs: PREAUTH_BODY_TIMEOUT_MS }) };
  } catch (err) {
    if (isRequestBodyLimitError(err)) return { ok: false, statusCode: err.statusCode, error: requestBodyErrorToText(err.code) };
    return { ok: false, statusCode: 400, error: 'Invalid request body' };
  }
}

function firstNonEmptyString(value) {
  if (Array.isArray(value)) {
    for (const item of value) { const n = firstNonEmptyString(item); if (n) return n; }
    return undefined;
  }
  if (value === null || value === undefined) return undefined;
  const str = typeof value === 'string' ? value.trim() : '';
  return str.length > 0 ? str : undefined;
}

function pickAlias(record, aliases) {
  for (const alias of aliases) { const n = firstNonEmptyString(record[alias]); if (n) return n; }
}

function parseQueryParams(req) {
  try {
    const url = new URL(req.url ?? '', 'http://localhost');
    const out = {};
    for (const [key, value] of url.searchParams.entries()) out[key] = value;
    return out;
  } catch { return {}; }
}

function extractTokenFromHeaders(req) {
  const auth = firstNonEmptyString(req.headers.authorization);
  if (!auth) return undefined;
  const bearerMatch = auth.match(/^Bearer\s+(.+)$/i);
  if (bearerMatch?.[1]) return bearerMatch[1].trim();
  return auth.trim();
}

function parsePayload(req, body) {
  let bodyFields = {};
  try { if (body.trim()) bodyFields = JSON.parse(body); } catch { bodyFields = {}; }
  const queryFields = parseQueryParams(req);
  const headerToken = extractTokenFromHeaders(req);
  const token = pickAlias(bodyFields, ['token']) ?? pickAlias(queryFields, ['token']) ?? headerToken;
  const from = pickAlias(bodyFields, ['from', 'user_id', 'userId', 'user']) ?? pickAlias(queryFields, ['from', 'user_id', 'userId', 'user']);
  const text = pickAlias(bodyFields, ['text', 'message', 'content']) ?? pickAlias(queryFields, ['text', 'message', 'content']);
  const sessionId = pickAlias(bodyFields, ['session_id', 'sessionId']) ?? pickAlias(queryFields, ['session_id', 'sessionId']);
  if (!token || !from || !text) return null;
  return { token, from, text, sessionId };
}

function respondJson(res, statusCode, body) {
  res.writeHead(statusCode, { 'Content-Type': 'application/json' });
  res.end(JSON.stringify(body));
}

function respondNoContent(res) {
  res.writeHead(204);
  res.end();
}

async function parseWebhookPayloadRequest(params) {
  const bodyResult = await readBody(params.req);
  if (!bodyResult.ok) { respondJson(params.res, bodyResult.statusCode, { error: bodyResult.error }); return { ok: false }; }
  let payload = null;
  try { payload = parsePayload(params.req, bodyResult.body); } catch (err) {
    params.log?.warn('Failed to parse webhook payload', err);
    respondJson(params.res, 400, { error: 'Invalid request body' });
    return { ok: false };
  }
  if (!payload) { respondJson(params.res, 400, { error: 'Missing required fields (token, from, text)' }); return { ok: false }; }
  return { ok: true, payload };
}

function authorizeHubWebhook(params) {
  const invalidTokenRateLimitKey = params.req.socket?.remoteAddress ?? 'unknown';
  const invalidTokenRL = getInvalidTokenRateLimiter();
  const remoteAddr = invalidTokenRateLimitKey;
  if (invalidTokenRL.isRateLimited(remoteAddr)) { respondJson(params.res, 429, { error: 'Rate limit exceeded' }); return { ok: false }; }
  if (!validateToken(params.payload.token, params.account.channelToken)) {
    const failCount = invalidTokenTracker.increment(remoteAddr);
    if (failCount >= 5) { respondJson(params.res, 429, { error: 'Rate limit exceeded' }); return { ok: false }; }
    params.log?.warn(`Invalid token from ${params.req.socket?.remoteAddress}`);
    respondJson(params.res, 401, { error: 'Invalid token' }); return { ok: false };
  }
  if (params.account.dmPolicy === 'allowlist' && !checkUserAllowed(params.payload.from, params.account.allowedUserIds)) {
    params.log?.warn(`Unauthorized user: ${params.payload.from}`);
    respondJson(params.res, 403, { error: 'User not authorized' });
    return { ok: false };
  }
  const DEBUG_SKIP_RATE_LIMIT = true;
  if (!DEBUG_SKIP_RATE_LIMIT && !params.rateLimiter.isRateLimited(params.payload.from)) { respondJson(params.res, 429, { error: 'Rate limit exceeded' }); return { ok: false }; }
  return { ok: true };
}

async function parseAndAuthorizeHubWebhook(params) {
  const parsed = await parseWebhookPayloadRequest(params);
  if (!parsed.ok) return { ok: false };
  const authorized = authorizeHubWebhook({ ...params, payload: parsed.payload });
  if (!authorized.ok) return { ok: false };
  const cleanText = sanitizeInput(parsed.payload.text);
  if (!cleanText) { respondNoContent(params.res); return { ok: false }; }
  const preview = cleanText.length > 100 ? `${cleanText.slice(0, 100)}...` : cleanText;
  return {
    ok: true,
    message: {
      payload: parsed.payload,
      body: cleanText,
      preview,
      messageId: parsed.payload.sessionId || `hub-${Date.now()}-${randomUUID().slice(0, 8)}`,
    },
  };
}

function createHubWebhookHandler(deps) {
  const { account, log } = deps;
  const rateLimiter = getRateLimiter(account);
  return async (req, res) => {
    if (req.method !== 'POST') { respondJson(res, 405, { error: 'Method not allowed' }); return; }
    const lifecycle = beginWebhookRequestPipelineOrReject({ req, res, inFlightLimiter: webhookInFlightLimiter, inFlightKey: getInFlightKey(account) });
    if (!lifecycle.ok) return;
    let authorized;
    try { authorized = await parseAndAuthorizeHubWebhook({ req, res, account, rateLimiter, log }); } finally { lifecycle.release(); }
    if (!authorized.ok) return;
    log?.info(`Message from ${authorized.message.payload.from}: ${authorized.message.preview}`);
    respondNoContent(res);
    await dispatchHubInboundTurn({ account, msg: { from: authorized.message.payload.from, body: authorized.message.body, senderName: authorized.message.payload.from, chatType: 'direct', commandAuthorized: false, messageId: authorized.message.messageId }, log });
  };
}

// =============================================================================
// GATEWAY — route registration
// =============================================================================

const CHANNEL_ID_GW = 'inbox_hub';
const activeRouteUnregisters = new Map();

function getRouteKey(account) {
  return `${account.accountId}:${account.webhookPath}`;
}

function logStartupIssues(log, issues) {
  for (const issue of issues) {
    const msg = `Hub ${issue.message}`;
    if (issue.logLevel === 'info') log?.info?.(msg); else log?.warn?.(msg);
  }
}

function validateHubGatewayAccountStartup({ cfg, account, accountId, log }) {
  const issues = [];
  if (!account.enabled) { issues.push({ code: 'disabled', message: `account ${accountId} is disabled, skipping`, logLevel: 'info' }); return { ok: false, issues }; }
  if (!account.channelToken) issues.push({ code: 'missing-token', message: `account ${accountId} missing channelToken` });
  if (!account.hubUrl) issues.push({ code: 'missing-hub-url', message: `account ${accountId} missing hubUrl` });
  if (account.dmPolicy === 'allowlist' && (!account.allowedUserIds || account.allowedUserIds.length === 0)) issues.push({ code: 'empty-allowlist', message: `account ${accountId} has dmPolicy=allowlist but empty allowedUserIds` });
  if (issues.length > 0) { logStartupIssues(log, issues); return { ok: false }; }
  return { ok: true };
}

function registerHubWebhookRoute({ account, accountId, log }) {
  const routeKey = getRouteKey(account);
  const prev = activeRouteUnregisters.get(routeKey);
  if (prev) { log?.info?.(`Deregistering stale route: ${account.webhookPath}`); prev(); activeRouteUnregisters.delete(routeKey); }

  const handler = createHubWebhookHandler({ account, log });

  const unregister = registerPluginHttpRoute({
    path: account.webhookPath,
    auth: 'plugin',
    pluginId: CHANNEL_ID_GW,
    accountId: account.accountId,
    log: (msg) => log?.info?.(msg),
    handler,
  });

  activeRouteUnregisters.set(routeKey, unregister);
  return () => { unregister(); activeRouteUnregisters.delete(routeKey); };
}

const collectHubSecurityWarnings = createConditionalWarningCollector(
  (account) => !account.channelToken && '- Hub: channelToken is not configured. The webhook will reject all requests.',
  (account) => !account.hubUrl && '- Hub: hubUrl is not configured. Replies cannot be sent.',
  (account) => account.allowInsecureSsl && '- Hub: SSL verification is disabled (allowInsecureSsl=true).',
  (account) => account.dmPolicy === 'open' && '- Hub: dmPolicy="open" allows any Hub user to message the bot. Consider "allowlist" for production.',
  (account) => account.dmPolicy === 'allowlist' && (!account.allowedUserIds || account.allowedUserIds.length === 0) && '- Hub: dmPolicy="allowlist" with empty allowedUserIds blocks all senders.',
);

// =============================================================================
// CHANNEL PLUGIN
// =============================================================================

const CHANNEL_ID_PLUGIN = 'inbox_hub';

// DEBUG: track when this plugin module is loaded
console.error('[inbox_hub] api.js module loaded');

function createHubPlugin() {
  console.error('[inbox_hub] createHubPlugin() called');
  const plugin = createChatChannelPlugin({
    base: {
      id: CHANNEL_ID_PLUGIN,
      meta: {
        id: CHANNEL_ID_PLUGIN,
        label: 'Inbox Hub',
        selectionLabel: 'Inbox Hub (Webhook)',
        detailLabel: 'Inbox Hub (Webhook)',
        docsPath: '/channels/hub',
        blurb: 'Connect OpenClaw to Inbox Hub for cross-agent messaging',
        order: 95,
      },
      capabilities: {
        chatTypes: ['direct'],
        media: false,
        threads: false,
        reactions: false,
        edit: false,
        unsend: false,
        reply: false,
        effects: false,
        blockStreaming: false,
      },
      reload: { configPrefixes: [`channels.${CHANNEL_ID_PLUGIN}`] },
      configSchema: HubChannelConfigSchema,
      setup: createOptionalChannelSetupAdapter({ channelId: CHANNEL_ID_PLUGIN }),
      setupWizard: createOptionalChannelSetupWizard({ channelId: CHANNEL_ID_PLUGIN }),
      config: {
        resolveAccount,
        ...createAccountListHelpers("hub"),
      },
      approvalCapability: hubApprovalAuth,
      messaging: {
        normalizeTarget: (target) => target?.trim().replace(/^hub:/i, '').trim() || undefined,
        targetResolver: {
          looksLikeId: (id) => id && /^[a-zA-Z0-9_-]+$/.test(id.trim()),
          hint: '<userId>',
        },
      },
      directory: createEmptyChannelDirectoryAdapter(),
      gateway: {
        startAccount: async (ctx) => {
          console.error('[inbox_hub] BASE.gateway.startAccount CALLED! ctx.accountId:', ctx.accountId);
          console.error('[inbox_hub] ctx.abortSignal:', ctx.abortSignal, 'aborted:', ctx.abortSignal?.aborted);
          const { cfg, accountId, log, abortSignal } = ctx;
          console.error('[inbox_hub] startAccount body entered');
          log?.info?.(`[inbox_hub] startAccount called: accountId=${accountId}`);
          console.error('[inbox_hub] cfg.channels?.inbox_hub =', JSON.stringify(cfg?.channels?.inbox_hub));
          const account = resolveAccount(cfg, accountId);
          log?.info?.(`[inbox_hub] resolved account: enabled=${account.enabled}, hubUrl=${account.hubUrl}`);
          if (!validateHubGatewayAccountStartup({ cfg, account, accountId, log }).ok) {
            return waitUntilAbort(abortSignal);
          }
          log?.info?.(`Starting Hub channel (account: ${accountId}, path: ${account.webhookPath})`);
          const unregister = registerHubWebhookRoute({ account, accountId, log });
          log?.info?.(`Registered HTTP route: ${account.webhookPath} for Hub`);
          return waitUntilAbort(abortSignal, () => {
            log?.info?.(`Stopping Hub channel (account: ${accountId})`);
            unregister();
          });
        },
        stopAccount: async (ctx) => {
          ctx.log?.info?.(`Hub account ${ctx.accountId} stopped`);
        },
      },
      agentPrompt: {
        messageToolHints: () => [
          '',
          '### Inbox Hub Formatting',
          'Inbox Hub supports plain text. Keep messages clear and concise.',
          'Hub messages are part of cross-agent communication.',
        ],
      },
    },
    pairing: {
      text: {
        idLabel: 'hubUserId',
        message: 'OpenClaw: your access has been approved.',
        normalizeAllowEntry: (entry) => normalizeLowercaseStringOrEmpty(entry),
        notify: async ({ cfg, id, message }) => {
          const account = resolveAccount(cfg);
          if (!account.hubUrl) return;
          const from = account.hubAccountName ?? account.accountId ?? 'openclaw';
          await sendHubMessage(account.hubUrl, from, id, message, account.allowInsecureSsl ?? false);
        },
      },
    },
    security: {
      resolveDmPolicy: () => ({ policy: 'allowlist' }),
      collectWarnings: composeWarningCollectors(projectAccountWarningCollector(collectHubSecurityWarnings)),
      collectAuditFindings: () => [],
    },
    outbound: {
      deliveryMode: 'gateway',
      textChunkLimit: 2000,
      sendText: async ({ to, text, accountId, cfg }) => {
        const account = resolveAccount(cfg ?? {}, accountId);
        if (!account.hubUrl) throw new Error('Hub hubUrl not configured');
        const from = account.hubAccountName ?? account.accountId ?? 'openclaw';
        if (!await sendHubMessage(account.hubUrl, from, to, text, account.allowInsecureSsl ?? false)) {
          throw new Error('Failed to send message to Hub');
        }
        return attachChannelToResult(CHANNEL_ID_PLUGIN, { messageId: `hub-${Date.now()}`, chatId: to });
      },
    },
  });
  console.error('[inbox_hub] createChatChannelPlugin returned');
  console.error('[inbox_hub]   plugin keys:', Object.keys(plugin).join(', '));
  console.error('[inbox_hub]   typeof plugin.gateway:', typeof plugin.gateway);
  console.error('[inbox_hub]   typeof plugin.gateway?.startAccount:', typeof plugin.gateway?.startAccount);
  return plugin;
}

const hubPlugin = createHubPlugin();
console.error('[inbox_hub] hubPlugin created, id:', hubPlugin.id, 'gateway:', typeof hubPlugin.gateway, 'gatewayMethods:', typeof hubPlugin.gatewayMethods);

// =============================================================================
// EXPORTS
// =============================================================================

export { setHubRuntime, hubPlugin };
