<template>
  <form class="filters" aria-label="筛选课次统计" @submit.prevent="submit">
    <div class="seg" role="group" aria-label="课次状态">
      <button v-for="option in STATUS_OPTIONS" :key="option.value" type="button"
        :aria-pressed="(status ?? 'all') === option.value" @click="status = option.value">{{ option.label }}</button>
    </div>
    <div class="field-id">
      <input
        v-model="coachId"
        class="input"
        type="text"
        inputmode="numeric"
        placeholder="教练编号"
        aria-label="教练编号"
        maxlength="19"
        :aria-invalid="coachInvalid || undefined"
        :aria-describedby="coachInvalid ? 'coach-id-error' : undefined"
        @input="onCoachInput"
      />
      <p v-if="coachInvalid" id="coach-id-error" class="field__error">教练编号应是不以 0 开头的正整数。</p>
    </div>
    <div class="field-id">
      <input
        v-model="roomId"
        class="input"
        type="text"
        inputmode="numeric"
        placeholder="场地编号"
        aria-label="场地编号"
        maxlength="19"
        :aria-invalid="roomInvalid || undefined"
        :aria-describedby="roomInvalid ? 'room-id-error' : undefined"
        @input="onRoomInput"
      />
      <p v-if="roomInvalid" id="room-id-error" class="field__error">场地编号应是不以 0 开头的正整数。</p>
    </div>
    <span class="btns">
      <button v-if="showClear" type="button" class="btn btn-quiet" @click="clear">清除筛选</button>
      <button type="submit" class="btn btn-secondary">应用</button>
    </span>
  </form>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue'
import { isEntityId } from '../../../shared/api/types'
import { SESSION_STATUS_LABELS } from '../format'
import type { SessionReportStatus } from '../api'

export interface SessionFilterDraft {
  status: SessionReportStatus | undefined
  coachId: string
  roomId: string
}

const STATUS_OPTIONS: ReadonlyArray<{ value: SessionReportStatus | 'all'; label: string }> = [
  { value: 'all', label: '全部' },
  { value: 'scheduled', label: SESSION_STATUS_LABELS.scheduled },
  { value: 'completed', label: SESSION_STATUS_LABELS.completed },
  { value: 'cancelled', label: SESSION_STATUS_LABELS.cancelled },
]

const props = defineProps<{
  status: SessionReportStatus | undefined
  coachId: string
  roomId: string
  showClear: boolean
}>()
const emit = defineEmits<{ apply: [draft: SessionFilterDraft]; clear: [] }>()

// 草稿不立即生效：点「应用」或回车才提交；「全部」不带参数。
const status = ref<SessionReportStatus | 'all'>(props.status ?? 'all')
const coachId = ref(props.coachId)
const roomId = ref(props.roomId)
watch(() => [props.status, props.coachId, props.roomId] as const, ([nextStatus, nextCoach, nextRoom]) => {
  status.value = nextStatus ?? 'all'
  coachId.value = nextCoach
  roomId.value = nextRoom
})

const coachInvalid = ref(false)
const roomInvalid = ref(false)

/** 编号输入只留数字：输入框回写裁剪后的值，草稿同步。 */
function onCoachInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const digits = input.value.replace(/\D/g, '')
  if (digits !== input.value) {
    input.value = digits
    coachId.value = digits
  }
}

function onRoomInput(event: Event): void {
  const input = event.target as HTMLInputElement
  const digits = input.value.replace(/\D/g, '')
  if (digits !== input.value) {
    input.value = digits
    roomId.value = digits
  }
}

function submit(): void {
  coachInvalid.value = coachId.value !== '' && !isEntityId(coachId.value)
  roomInvalid.value = roomId.value !== '' && !isEntityId(roomId.value)
  if (coachInvalid.value || roomInvalid.value) return
  emit('apply', {
    status: status.value === 'all' ? undefined : status.value,
    coachId: coachId.value,
    roomId: roomId.value,
  })
}

/** 只清状态与编号，不动日期。 */
function clear(): void {
  status.value = 'all'
  coachId.value = ''
  roomId.value = ''
  coachInvalid.value = false
  roomInvalid.value = false
  emit('clear')
}
</script>
