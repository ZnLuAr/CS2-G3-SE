<template>
  <form class="sheet form" novalidate aria-label="提交评价" @submit.prevent="submit">
    <slot></slot>
    <p class="form__legend">带 * 的为必填项</p>
    <FormField
      id="review-booking"
      label="预约编号"
      required
      hint="填写本人已完成的私教课预约编号。"
      :error="errors.bookingId"
    >
      <template #default="{ id, invalid, required, describedby }">
        <input
          :id="id"
          :value="bookingId"
          class="input"
          type="text"
          inputmode="numeric"
          name="bookingId"
          autocomplete="off"
          maxlength="19"
          :readonly="frozen"
          :aria-invalid="invalid"
          :aria-required="required"
          :aria-describedby="describedby"
          @input="onIdInput($event, 'bookingId')"
        />
      </template>
    </FormField>

    <FormField id="review-rating" label="评分" required :error="errors.rating">
      <template #default="{ id, describedby }">
        <div :id="id" :aria-describedby="describedby">
          <RatingPicker v-model="rating" />
        </div>
      </template>
    </FormField>

    <FormField
      id="review-comment"
      label="留言"
      hint="可留空，最多 1000 字。"
      :error="errors.comment"
    >
      <template #default="{ id, invalid, describedby }">
        <textarea
          :id="id"
          v-model="comment"
          class="input textarea"
          name="comment"
          :readonly="frozen"
          :aria-invalid="invalid"
          :aria-describedby="describedby"
        ></textarea>
        <p id="review-comment-count" class="footnote comment-count">已输入 {{ count }} / 1000 字</p>
      </template>
    </FormField>

    <div class="form__actions">
      <button type="submit" class="btn btn-primary" :disabled="submitting">{{ submitting ? '正在提交…' : '提交评价' }}</button>
    </div>
    <p class="footnote">每条预约只能评价一次。预约还没完成或已评价过时，会提示后端返回的原因。</p>
  </form>
</template>
<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import FormField from '../../../shared/components/FormField.vue'
import { isEntityId } from '../../../shared/api/types'
import RatingPicker from './RatingPicker.vue'

/**
 * 提交评价表单：预约编号、评分、留言三字段。前端校验不通过不发请求；
 * 预约编号的取值来源收在这个组件里（当前是文本输入框），将来接预约选择器时只替换这一格，不改提交逻辑。
 */
export interface ReviewFormInput {
  bookingId: string
  rating: number
  comment: string
}

const props = defineProps<{ submitting: boolean; frozen?: boolean }>()
const emit = defineEmits<{ submit: [input: ReviewFormInput] }>()

const bookingId = ref('')
const rating = ref(0)
const comment = ref('')
const errors = reactive<{ bookingId?: string; rating?: string; comment?: string }>({})

const frozen = computed(() => props.frozen || props.submitting)
/** 留言按码点计数，与后端 Python len 的口径一致。 */
const count = computed(() => Array.from(comment.value).length)

watch(bookingId, () => { delete errors.bookingId })
watch(rating, () => { delete errors.rating })
watch(comment, () => { delete errors.comment })

function onIdInput(event: Event, target: 'bookingId'): void {
  const input = event.target as HTMLInputElement
  const next = input.value.replace(/\D/g, '').replace(/^0+(?=\d)/, '')
  if (input.value !== next) input.value = next
  if (target === 'bookingId') bookingId.value = next
}

/** 提交前校验：编号非空且是规范编号、评分已选、留言去首尾空白后 ≤ 1000 码点。 */
function submit(): void {
  if (props.submitting) return
  delete errors.bookingId
  delete errors.rating
  delete errors.comment
  if (!bookingId.value) errors.bookingId = '请填写预约编号。'
  else if (!isEntityId(bookingId.value)) errors.bookingId = '预约编号应是不以 0 开头的正整数。'
  if (rating.value < 1 || rating.value > 5) errors.rating = '请选择 1～5 星的评分。'
  if (Array.from(comment.value.trim()).length > 1000) errors.comment = '评价留言最多 1000 字。'
  if (errors.bookingId || errors.rating || errors.comment) return
  // 留言原样提交（不 strip）：长度与修剪的统一规则在服务层。
  emit('submit', { bookingId: bookingId.value, rating: rating.value, comment: comment.value })
}

/** 回到空表单：成功面板的「再评价一条」用。 */
function reset(): void {
  bookingId.value = ''
  rating.value = 0
  comment.value = ''
  delete errors.bookingId
  delete errors.rating
  delete errors.comment
}

/** 服务端 422 的字段消息显示在对应字段下；对不上字段的与 403/404/409 由页面显示在表单顶部。 */
function setFieldError(field: 'bookingId' | 'rating' | 'comment', message: string): void {
  errors[field] = message
}

defineExpose({ reset, setFieldError, values: () => ({ bookingId: bookingId.value, rating: rating.value, comment: comment.value }) })
</script>
