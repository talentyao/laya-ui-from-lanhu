// 用法: node mcp_stdio_test.mjs <lanhu-mcp dist/index.js 路径>
import { createRequire } from 'node:module';
import path from 'node:path';
const dist = process.argv[2];
const require = createRequire(path.join(path.dirname(path.dirname(dist)), 'package.json'));
const { Client } = require('@modelcontextprotocol/sdk/client/index.js');
const { StdioClientTransport } = require('@modelcontextprotocol/sdk/client/stdio.js');
const transport = new StdioClientTransport({ command: 'node', args: [dist] });
const client = new Client({ name: 'tester', version: '1.0.0' });
await client.connect(transport);
const tools = await client.listTools();
console.log('TOOLS(' + tools.tools.length + '):', tools.tools.map(t => t.name).join(', '));
const r = await client.callTool({ name: 'lanhu_list_designs', arguments: { project: '未来三国', keyword: '签到' } });
const txt = r.content.map(c => c.text).join('\n');
console.log('lanhu_list_designs err=' + !!r.isError + ' =>', txt.slice(0, 400));
await client.close();
