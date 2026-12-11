<template>
  <section class="course-tags" aria-labelledby="course-tags-title">
    <h3 id="course-tags-title" class="section-title" tabindex="-1">课程标签</h3>

    <NoticeBar v-if="tagPendingKind" variant="warn" :title="PENDING_TITLES[tagPendingKind]">
      <p>{{ pendingBody }}</p>
      <template #actions>
        <!-- 按结论切换主次：没有结论、无法自动判定与查询失败时主查「重新确认」；不一致说明上次写入没有生效，「重新提交」升为主。 -->
        <button type="button" class="btn" :class="verifyPrimary ? 'btn-primary' : 'btn-secondary'" :aria-disabled="verifying ? 'true' : undefined" :aria-busy="verifying ? 'true' : undefined" @click="refreshVerify">
          {{ verifying ? '正在查询…' : '重新确认' }}
      </button>
        <!-- 「重新提交」在提交在途时置 aria-disabled 与 aria-busy 而不是 disabled：真禁用会把键盘用户的焦点交回 body，提交结束也不回来，点击由 resubmit 开头的守卫拦住。 -->
        <button type="button" class="btn" :class="resubmitPrimary ? 'btn-primary' : 'btn-secondary'" :aria-disabled="busy ? 'true' : undefined" :aria-busy="busy ? 'true' : undefined" @click="resubmit">重新提交</button>
      </template>
    </NoticeBar>
    <NoticeBar v-else-if="notice" :variant="notice.variant" :title="notice.title">{{ notice.message }}</NoticeBar>
    <NoticeBar v-else-if="sectionError" variant="err">{{ sectionError }}</NoticeBar>

    <form class="course-tags__add" novalidate @submit.prevent="submitAdd">
      <FormField :id="tagId" label="新标签" hint="1～32 位小写字母、数字、下划线或短横线，以字母开头，例如 fat-loss、hiit_45。" :error="addFieldError ?? undefined">
        <template #default="{ id, invalid, describedby }">
          <div class="course-tags__row">
            <input
              :id="id"
              v-model="tagDraft"
              class="input"
              type="text"
              autocomplete="off"
              spellcheck="false"
              :readonly="frozen"
              :aria-invalid="invalid"
              :aria-describedby="describedby"
            />
            <button type="submit" class="btn btn-secondary" :disabled="frozen">{{ adding ? '正在添加…' : '添加标签' }}</button>
          </div>
        </template>
      </FormField>
    </form>

    <LoadingState v-if="isPending" message="正在加载课程标签…" />
    <ErrorState
      v-else-if="isError && !data"
      title="课程标签加载失败"
      :message="loadFailureMessage(error)"
      retryable
      retry-label="重试"
      @retry="refetch()"
    />
    <template v-else-if="data">
      <ErrorState
        v-if="isError"
        title="课程标签刷新失败"
        :message="loadFailureMessage(error)"
        retryable
        retry-label="重试"
        @retry="refetch()"
      />
      <EmptyState v-if="data.total === 0" title="这个模板还没有标签" message="添加标签后，推荐课程时可以按标签匹配。" />
      <template v-else>
        <table class="data course-tag-table">
          <thead>
            <tr>
              <th class="c-tag" scope="col">标签</th>
              <th class="c-tagged" scope="col">添加时间</th>
              <th class="c-act" scope="col">操作</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="item in data.items" :key="item.tag">
              <td class="c-tag">{{ item.tag }}</td>
              <td class="c-tagged num">{{ formatDateTime(item.createdAt) }}</td>
              <td class="c-act">
                <button type="button" class="btn btn-danger" :disabled="frozen" :aria-label="`移除标签 ${item.tag}`" @click="askRemove(item.tag)">移除</button>
              </td>
            </tr>
          </tbody>
        </table>
        <PaginationBar
          :page="page"
          :page-size="pageSize"
          :total="data.total"
          noun="个标签"
          @update:page="page = $event"
          @update:page-size="onPageSize"
        />
      </template>
    </template>

    <ConfirmDialog
      v-if="removingTag"
      v-model:open="removeDialogOpen"
      title="移除标签？"
      :message="`将从「${courseName}」移除标签「${removingTag}」。移除后推荐课程时不再按这个标签匹配；之后可以重新添加。`"
      confirm-label="确认移除"
      danger
      @confirm="confirmRemove"
    />
  </section>
</template>
<script setup lang="ts">
import { computed, onUnmounted, ref, useId, watch } from 'vue'
import { useQuery, useQueryClient } from '@tanstack/vue-query'
import ConfirmDialog from '../../../../shared/components/ConfirmDialog.vue'
import EmptyState from '../../../../shared/components/EmptyState.vue'
import ErrorState from '../../../../shared/components/ErrorState.vue'
import FormField from '../../../../shared/components/FormField.vue'
import LoadingState from '../../../../shared/components/LoadingState.vue'
import NoticeBar from '../../../../shared/components/NoticeBar.vue'
import PaginationBar from '../../../../shared/components/PaginationBar.vue'
import { ApiError, invalidFields, isUnknownOutcome, loadFailureMessage } from '../../../../shared/api/errors'
import type { EntityId } from '../../../../shared/api/types'
import { formatDateTime } from '../../../../shared/format'
import { useAppContext } from '../../../../app/context'
import { COURSE_TAG_PATTERN, isCourseTagRemoval, isCourseTagView, useCourseApi } from '../api'

/** 标签写操作的结果未知：添加与移除都按全量标签列表比对。 */
type TagPendingKind = 'add' | 'remove'
/** 待核实提示条的说明：unchecked 刚进入，querying 正在核实，mismatch 查到但与目标不一致，too-many 标签太多无法自动判定，failed 查询本身失败。 */
type VerifyNote = 'unchecked' | 'querying' | 'mismatch' | 'too-many' | 'failed'
/** 分区提示条：成功（含核实确认）、重复标签的错误、标签已不在的信息。 */
type SectionNotice = { variant: 'ok' | 'err' | 'info'; title?: string; message: string }

const PENDING_TITLES: Record<TagPendingKind, string> = {
  add: '添加结果待核实',
  remove: '移除结果待核实',
}

const props = defineProps<{ courseId: EntityId; courseName: string; holdsPrimary?: boolean }>()
const emit = defineEmits<{ 'not-found': []; 'pending-change': [pending: boolean] }>()

const api = useCourseApi()
const queryClient = useQueryClient()
const { auth } = useAppContext()
// 页面挂载时路由守卫已经恢复了身份；换账号会卸载整个课程管理页并清空缓存，所以账号只在 setup 读一次。
const owner = auth.actor?.accountId ?? 'anonymous'

const tagId = useId()

// 分页留在分区内存里（不写地址栏）；换目标模板回到第 1 页。
const page = ref(1)
const pageSize = ref(20)

const tagDraft = ref('')
const addFieldError = ref<string | null>(null)
const sectionError = ref<string | null>(null)
const notice = ref<SectionNotice | null>(null)

// useQuery 返回一组 ref，解构后在模板里直接使用；查询键带上当前账号、模板编号与分页，取消信号交给接口适配。
const { data, isPending, isError, error, refetch } = useQuery({
  queryKey: computed(() => ['course-tags', owner, props.courseId, page.value, pageSize.value]),
  queryFn: ({ queryKey, signal }) =>
    api.listCourseTags(queryKey[2] as EntityId, { page: queryKey[3] as number, pageSize: queryKey[4] as number }, signal),
})

/** 后端对「模板不存在」返回 404：分区不显示，整个面板转「没有找到这个模板」。 */
watch(isError, () => {
  if (isError.value && error.value instanceof ApiError && error.value.status === 404) emit('not-found')
})

// 移除或翻页取回后当前页没有标签且不是第 1 页：自动回到最后一页，不显示空页。
watch(data, next => {
  if (next && next.items.length === 0 && next.total > 0 && page.value > 1) {
    page.value = Math.max(1, Math.ceil(next.total / pageSize.value))
  }
})

// 用户改动输入后，行内错误说明不再对应输入内容，先清掉。
watch(tagDraft, () => { addFieldError.value = null })

// ===== 请求在途与冻结 =====

const adding = ref(false)
const removing = ref(false)
const verifying = computed(() => verifyNote.value === 'querying')
const busy = computed(() => adding.value || removing.value || verifying.value)
/** 待核实与请求在途期间输入只读、添加与移除按钮禁用。 */
const frozen = computed(() => busy.value || tagPendingKind.value !== null)
/** 提示条里的主按钮跟着结论走，只切换类名、按钮元素不重建（重建会让键盘焦点掉回页面）：没有结论、无法自动判定与查询失败时主查「重新确认」；不一致说明上次写入没有生效，「重新提交」升为主。 */
const verifyPrimary = computed(() => props.holdsPrimary && verifyNote.value !== 'mismatch')
const resubmitPrimary = computed(() => props.holdsPrimary && verifyNote.value === 'mismatch')

// ===== 添加标签 =====

async function submitAdd(): Promise<void> {
  if (busy.value) return
  addFieldError.value = null
  sectionError.value = null
  const tag = tagDraft.value.trim()
  if (!tag) {
    addFieldError.value = '请填写标签。'
    return
  }
  if (!COURSE_TAG_PATTERN.test(tag)) {
    addFieldError.value = '标签须为 1～32 位小写字母、数字、下划线或短横线，并以字母开头。'
    return
  }
  adding.value = true
  try {
    const created = await api.addCourseTag(props.courseId, tag)
    // 2xx 但响应体不是标签：结果按未知处理，停在待核实。
    if (!isCourseTagView(created)) {
      startPending('add', tag)
      return
    }
    addSucceeded(tag, false)
  } catch (cause) {
    handleAddError(cause, tag)
  } finally {
    adding.value = false
  }
}

/** 添加成功：提示条写明结果，输入清空，该模板的标签缓存失效重取（停当前页）。 */
function addSucceeded(tag: string, verified: boolean): void {
  setPending(null)
  notice.value = {
    variant: 'ok',
    title: '标签已添加',
    message: verified ? `「${tag}」已添加到「${props.courseName}」。结果经重新确认核实。` : `「${tag}」已添加到「${props.courseName}」。`,
  }
  tagDraft.value = ''
  void invalidateTags()
}

function handleAddError(cause: unknown, tag: string): void {
  // 接口适配把请求失败都包成 ApiError；走到这里的是意料之外的异常，结果同样按未知处理。
  if (!(cause instanceof ApiError)) {
    startPending('add', tag)
    return
  }
  if (isUnknownOutcome(cause)) {
    startPending('add', tag)
    return
  }
  if (cause.status === 401) return
  if (cause.status === 404) {
    // 分区已卸载时迟到的 404 不再通知父组件，避免把编辑表单或待核实提示整块换成「没有找到这个模板」。
    if (unmounted) return
    emit('not-found')
    return
  }
  // 重复标签（409）：结果已经明确（上一次提交已生效），退出待核实；提示后刷新现有标签，输入保留方便对照。
  if (cause.status === 409) {
    setPending(null)
    notice.value = { variant: 'err', message: '该课程已存在相同标签。列表已刷新，可以直接使用已有标签。' }
    void invalidateTags()
    return
  }
  const fields = cause.status === 422 ? invalidFields(cause) : []
  if (fields.length === 1 && fields[0] === 'tag') addFieldError.value = cause.payload.message
  else sectionError.value = cause.payload.message
}

// ===== 移除标签 =====

const removingTag = ref<string | null>(null)
const removeDialogOpen = ref(false)

function askRemove(tag: string): void {
  if (frozen.value) return
  removingTag.value = tag
  removeDialogOpen.value = true
}

// 对话框被关闭（Esc、点遮罩、「取消」）时只关掉，不做动作。
watch(removeDialogOpen, open => { if (!open) removingTag.value = null })

function confirmRemove(): void {
  const tag = removingTag.value
  if (!tag) return
  void sendRemove(tag)
}

async function sendRemove(tag: string): Promise<void> {
  notice.value = null
  sectionError.value = null
  removing.value = true
  try {
    const result = await api.removeCourseTag(props.courseId, tag)
    // 2xx 但响应体不是移除结果：结果按未知处理，停在待核实。
    if (!isCourseTagRemoval(result)) {
      startPending('remove', tag)
      return
    }
    if (result.removed) removeSucceeded(tag, false)
    else alreadyAbsent(tag)
  } catch (cause) {
    handleRemoveError(cause, tag)
  } finally {
    removing.value = false
  }
}

/** 移除成功：提示条写明结果，标签缓存失效重取；当前页空了由数据 watch 自动回到最后一页。 */
function removeSucceeded(tag: string, verified: boolean): void {
  setPending(null)
  notice.value = {
    variant: 'ok',
    title: '标签已移除',
    message: verified ? `「${tag}」已从「${props.courseName}」移除。结果经重新确认核实。` : `「${tag}」已从「${props.courseName}」移除。`,
  }
  void invalidateTags()
}

/** 标签已经不在（removed=false）：按信息提示条说明并刷新现有标签。 */
function alreadyAbsent(tag: string): void {
  setPending(null)
  notice.value = { variant: 'info', message: `标签「${tag}」已经不在这个模板上，列表已刷新。` }
  void invalidateTags()
}

function handleRemoveError(cause: unknown, tag: string): void {
  if (!(cause instanceof ApiError)) {
    startPending('remove', tag)
    return
  }
  if (isUnknownOutcome(cause)) {
    startPending('remove', tag)
    return
  }
  if (cause.status === 401) return
  if (cause.status === 404) {
    // 同上：分区卸载后迟到的 404 不再通知父组件。
    if (unmounted) return
    emit('not-found')
    return
  }
  // 其余失败：提示后端说明原文，列表不动。
  sectionError.value = cause.payload.message
}

// ===== 结果待核实（添加与移除共用一套全量比对流程） =====

const tagPendingKind = ref<TagPendingKind | null>(null)
/** 待核实的标签；添加与移除都用它重新提交与比对。 */
const pendingTag = ref('')
const verifyNote = ref<VerifyNote>('unchecked')

function setPending(kind: TagPendingKind | null, tag = ''): void {
  const wasPending = tagPendingKind.value !== null
  tagPendingKind.value = kind
  pendingTag.value = tag
  verifyNote.value = 'unchecked'
  // 分区已卸载（例如编辑态替换查看态）时，在途请求的回调不再让渡主按钮：父组件在进编辑态时已经重置。
  if (unmounted) return
  if (kind) {
    void verifyTarget()
    if (!wasPending) emit('pending-change', true)
  } else if (wasPending) {
    emit('pending-change', false)
  }
}

function startPending(kind: TagPendingKind, tag: string): void {
  notice.value = null
  sectionError.value = null
  setPending(kind, tag)
}

const pendingBody = computed(() => {
  switch (verifyNote.value) {
    case 'unchecked': return '上次提交没有收到明确结果。请先重新确认，再决定是否重新提交。'
    case 'querying': return '正在查询课程标签…'
    case 'mismatch':
      if (tagPendingKind.value === 'add') return `刚刚查询过，这个模板上还没有标签「${pendingTag.value}」。要添加就点「重新提交」。`
      return `刚刚查询过，标签「${pendingTag.value}」仍在这个模板上。要移除就点「重新提交」。`
    case 'too-many': return '这个模板的标签太多，无法自动核对，请翻页核对后再决定是否重新提交。'
    case 'failed': return '暂时无法查询，请稍后再点「重新确认」。'
  }
})

/**
 * 按全量标签列表比对写操作是否已生效：添加看标签在不在，移除看标签还剩不剩。
 * 全量取回（每页 100 条、最多 20 页）绕过 30 秒新鲜期；取满 2000 条仍没取完时不做判定，停在待核实。
 */
async function verifyTarget(): Promise<void> {
  const kind = tagPendingKind.value
  if (!kind || verifying.value) return
  notice.value = null
  sectionError.value = null
  verifyNote.value = 'querying'
  try {
    // 核实是一次性的主动查询，离线时不挂起等联网，直接落到「暂时无法查询」。
    const all = await queryClient.fetchQuery({
      queryKey: ['course-tags-all', owner, props.courseId],
      queryFn: ({ signal }) => api.listAllCourseTags(props.courseId, signal),
      staleTime: 0,
      retry: false,
      networkMode: 'always',
    })
    if (all.length >= 2000) {
      verifyNote.value = 'too-many'
      return
    }
    const present = all.some(item => item.tag === pendingTag.value)
    if (kind === 'add' && present) {
      addSucceeded(pendingTag.value, true)
      return
    }
    if (kind === 'remove' && !present) {
      removeSucceeded(pendingTag.value, true)
      return
    }
    verifyNote.value = 'mismatch'
  } catch {
    verifyNote.value = 'failed'
  }
}

async function refreshVerify(): Promise<void> {
  if (!tagPendingKind.value || verifying.value) return
  await verifyTarget()
}

/** 「重新提交」用同一个标签再发一次：添加重复返回 409（说明上一次已生效），移除重复返回 removed=false，两种都安全。 */
async function resubmit(): Promise<void> {
  const kind = tagPendingKind.value
  const tag = pendingTag.value
  if (!kind || busy.value) return
  if (kind === 'add') {
    adding.value = true
    try {
      const created = await api.addCourseTag(props.courseId, tag)
      if (!isCourseTagView(created)) {
        verifyNote.value = 'unchecked'
        void verifyTarget()
        return
      }
      addSucceeded(tag, false)
    } catch (cause) {
      handleAddError(cause, tag)
    } finally {
      adding.value = false
    }
    return
  }
  removing.value = true
  try {
    const result = await api.removeCourseTag(props.courseId, tag)
    if (!isCourseTagRemoval(result)) {
      verifyNote.value = 'unchecked'
      void verifyTarget()
      return
    }
    if (result.removed) removeSucceeded(tag, false)
    else alreadyAbsent(tag)
  } catch (cause) {
    handleRemoveError(cause, tag)
  } finally {
    removing.value = false
  }
}

/** 让这个模板的标签缓存失效：分页列表（前缀匹配所有页）与核实用的全量键。 */
function invalidateTags(): Promise<void> {
  return queryClient.invalidateQueries({ queryKey: ['course-tags', owner, props.courseId] })
    .then(() => queryClient.invalidateQueries({ queryKey: ['course-tags-all', owner, props.courseId] }))
    .then(() => undefined)
}

function onPageSize(size: number): void {
  pageSize.value = size
  page.value = 1
}

// 卸载后 setPending 不再向父组件发让渡事件；这里只翻标志位，不发事件。
let unmounted = false
onUnmounted(() => { unmounted = true })
</script>
