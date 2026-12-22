import { z } from 'zod'
import type { McpServer } from '@modelcontextprotocol/sdk/server/mcp.js'
import { parseLanhuUrl } from '../utils/link-parser.js'
import { LanhuApiClient } from '../core/api.js'

const apiClient = new LanhuApiClient()

function ok(obj: unknown) {
  return { content: [{ type: 'text' as const, text: JSON.stringify(obj, null, 2) }] }
}

function fail(err: any) {
  return { content: [{ type: 'text' as const, text: `查询失败: ${err?.message ?? err}` }], isError: true }
}

function shapeProject(e: any) {
  return {
    folderId: String(e.id ?? ''),
    projectId: e.sourceId ?? '',
    name: e.sourceName ?? '',
    type: e.sourceType ?? '',
    parentId: String(e.parentId ?? ''),
    updateTime: e.updateTime ?? '',
    createTime: e.createTime ?? '',
  }
}

export function registerListTools(server: McpServer): void {
  server.tool(
    'lanhu_list_teams',
    '列出当前蓝湖账号加入的团队（team_id、名称、公司、角色）。用于不知道 project_id 时先定位团队。',
    {},
    async () => {
      try {
        const teams = await apiClient.getTeams()
        let defaultTeamId = ''
        try { defaultTeamId = await apiClient.getDefaultTeamId() } catch { /* ignore */ }
        return ok({
          status: 'success',
          defaultTeamId,
          teams: teams.map((t: any) => ({
            teamId: t.id,
            name: t.name,
            company: t.company ?? t.enterprise_name ?? '',
            role: t.role?.display ?? t.role?.name ?? '',
            memberNum: t.member_num,
            isOwner: !!t.is_team_owner,
          })),
        })
      } catch (err) { return fail(err) }
    },
  )

  server.tool(
    'lanhu_list_projects',
    '列出蓝湖团队工作台里的项目（含 folderId 与 projectId）。只给项目名时自动在当前账号默认团队里查找；keyword 可按项目名模糊过滤。',
    {
      team_id: z.string().optional().describe('团队 ID（tenantId）。缺省用当前账号默认团队'),
      parent_id: z.string().optional().describe('父目录 ID，默认 0 即项目列表；传某项目 folderId 可查看项目内分组'),
      keyword: z.string().optional().describe('项目名模糊过滤（不区分大小写）'),
    },
    async ({ team_id, parent_id, keyword }) => {
      try {
        const tenantId = team_id || await apiClient.getDefaultTeamId()
        const entries = await apiClient.getAbstractFiles(tenantId, parent_id ?? 0)
        let projects = entries.filter((e: any) => e.sourceType === 'dc_prj').map(shapeProject)
        const others = entries.filter((e: any) => e.sourceType !== 'dc_prj').map(shapeProject)
        if (keyword) {
          const k = keyword.toLowerCase()
          projects = projects.filter((p) => p.name.toLowerCase().includes(k))
        }
        return ok({ status: 'success', teamId: tenantId, count: projects.length, projects, otherEntries: keyword ? [] : others })
      } catch (err) { return fail(err) }
    },
  )

  server.tool(
    'lanhu_list_designs',
    '列出指定蓝湖项目（如「未来三国」）下的全部设计稿：image_id、名称、宽高、更新时间。支持传项目名、project_id，或直接传团队蓝湖 URL；keyword 可按设计稿名模糊过滤。',
    {
      url: z.string().optional().describe('蓝湖 URL（含 tid/pid），传了则直接按 URL 查'),
      project: z.string().optional().describe('项目名（如「未来三国」）或 project_id'),
      project_id: z.string().optional().describe('项目 ID（pid / sourceId），优先级最高'),
      team_id: z.string().optional().describe('团队 ID（tid），缺省用默认团队或按项目名检索全部团队'),
      keyword: z.string().optional().describe('设计稿名模糊过滤（不区分大小写）'),
    },
    async ({ url, project, project_id, team_id, keyword }) => {
      try {
        let pid = project_id || ''
        let tid = team_id || ''
        if (!pid && url) {
          const p = parseLanhuUrl(url)
          pid = p.projectId; tid = tid || p.teamId
        }
        if (!pid && project) {
          // 先按名字在团队里找，再按 ID 兜底
          const tenants = tid ? [tid] : (await apiClient.getTeams()).map((t: any) => t.id as string)
          const k = project.toLowerCase()
          let hit: any = null
          for (const tn of tenants) {
            const entries = await apiClient.getAbstractFiles(tn, 0)
            hit = entries.find((e: any) => e.sourceType === 'dc_prj' && String(e.sourceName).toLowerCase() === k)
            if (hit) { tid = tn; break }
          }
          if (hit) pid = hit.sourceId
          else if (/^[0-9a-f-]{30,}$/i.test(project)) pid = project
          else throw new Error(`未找到名为「${project}」的项目`)
        }
        if (!pid) throw new Error('需要提供 url / project / project_id 之一')
        if (!tid) tid = await apiClient.getDefaultTeamId()
        const res = await apiClient.getDesigns(pid, tid)
        let designs = res.designs.map((d) => ({ id: d.id, name: d.name, width: d.width, height: d.height, updateTime: d.updateTime }))
        if (keyword) {
          const k = keyword.toLowerCase()
          designs = designs.filter((d) => String(d.name).toLowerCase().includes(k))
        }
        return ok({ status: 'success', projectId: pid, teamId: tid, projectName: res.projectName, count: designs.length, designs })
      } catch (err) { return fail(err) }
    },
  )
}
