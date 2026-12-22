import { z } from 'zod'
import fs from 'node:fs'
import path from 'node:path'
import type { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'
import { parseLanhuUrl, resolveImageId } from '../utils/link-parser.js'
import { LanhuApiClient } from '../core/api.js'
import { extractArtboards, toRawDesign, countNodes, type RawNode } from '../core/raw.js'

const apiClient = new LanhuApiClient()

/** 递归裁剪节点树深度，避免超大设计稿撑爆 MCP 返回体 */
function trimTree(nodes: RawNode[], maxDepth: number, depth = 1): RawNode[] {
  if (depth >= maxDepth) {
    return nodes.map((n) => ({ ...n, children: n.children?.length ? [{ ...n.children[0], children: undefined }] : undefined }))
  }
  return nodes.map((n) => ({
    ...n,
    children: n.children?.length ? trimTree(n.children, maxDepth, depth + 1) : undefined,
  }))
}

export function registerGetRawDesignTool(server: McpServer): void {
  server.tool(
    'lanhu_get_raw_design',
    '获取蓝湖设计稿的完整原始数据：保留每个图层的绝对/相对坐标、尺寸、层级、文字内容与样式。适用于需要精确还原布局的场景（如生成 LayaAir .lh 皮肤）。完整 JSON 落盘，返回画板清单与可选的节点树预览。',
    {
      url: z.string().describe('蓝湖 URL，含 tid/pid；detailDetach 链接的 child 参数会被优先识别'),
      image_id: z.string().optional().describe('设计图 ID，显式传入时优先级最高'),
      output_dir: z.string().optional().describe('原始 JSON 落盘目录，默认 page/lanhu-mcp-assets/raw/'),
      mode: z.enum(['summary', 'tree', 'full']).optional().describe(
        'summary=只返回画板清单与统计；tree=附带节点树预览；full=返回全部节点树（大设计稿慎用）。默认 summary',
      ),
      artboard: z.string().optional().describe('只看指定名称的画板，减少返回体积'),
      max_depth: z.number().optional().describe('tree 模式下节点树最大深度，默认 3'),
    },
    async ({ url, image_id, output_dir, mode = 'summary', artboard, max_depth = 3 }) => {
      try {
        const params = parseLanhuUrl(url)
        const picked = resolveImageId(params, image_id)
        const targetImageId = picked.imageId

        const { sketchData, sliceScale, isFigma, previewUrl } = await apiClient.getDesignJson(
          params.projectId, targetImageId, params.teamId,
        )

        const raw = toRawDesign(sketchData)

        // 完整原始 JSON 落盘（可能数 MB，不进 MCP 返回体）
        const outDir = output_dir ?? path.join(process.cwd(), 'page', 'lanhu-mcp-assets', 'raw')
        if (!fs.existsSync(outDir)) fs.mkdirSync(outDir, { recursive: true })
        const rawPath = path.join(outDir, `${targetImageId}.json`)
        fs.writeFileSync(rawPath, JSON.stringify({ sketchData, sliceScale, isFigma, previewUrl }, null, 2), 'utf-8')
        const treePath = path.join(outDir, `${targetImageId}.raw-tree.json`)
        fs.writeFileSync(treePath, JSON.stringify(raw, null, 2), 'utf-8')

        const selected = artboard
          ? raw.artboards.filter((a) => a.name === artboard)
          : raw.artboards
        if (artboard && selected.length === 0) {
          return {
            content: [{
              type: 'text',
              text: JSON.stringify({
                status: 'error',
                message: `画板 "${artboard}" 不存在。可用画板：${raw.artboards.map((a) => a.name).join('、')}`,
              }, null, 2),
            }],
            isError: true,
          }
        }

        const result: Record<string, unknown> = {
          status: 'success',
          imageId: targetImageId,
          imageIdSource: picked.source,
          boardName: raw.boardName,
          boardSize: `${raw.boardWidth}x${raw.boardHeight}`,
          sliceScale: raw.sliceScale,
          isFigma,
          previewUrl,
          rawJsonPath: rawPath,
          rawTreePath: treePath,
          artboards: selected.map((a) => ({
            ...a,
            nodeCount: countNodes(raw.nodes[a.name] ?? []),
          })),
          coordinateNote: 'raw-tree.json 里的 x/y 已减去画板 origin，是相对画板左上角的局部坐标；rawJsonPath 里保留的是绝对大画布坐标。',
        }

        if (mode === 'tree' || mode === 'full') {
          const tree: Record<string, RawNode[]> = {}
          for (const a of selected) {
            const nodes = raw.nodes[a.name] ?? []
            tree[a.name] = mode === 'full' ? nodes : trimTree(nodes, max_depth)
          }
          result.nodes = tree
        }

        return {
          content: [{ type: 'text', text: JSON.stringify(result, null, 2) }],
        }
      } catch (err: any) {
        return {
          content: [{ type: 'text', text: `获取原始数据失败: ${err.message}` }],
          isError: true,
        }
      }
    },
  )
}
