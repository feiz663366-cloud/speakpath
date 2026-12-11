<script setup lang="ts">
/**
 * 单题详情页。
 *
 * 为什么不直接在题库列表里展开答案：
 * Part 1 一道话题下挂 4 道题、Part 3 挂 3 道，展开后一屏塞满四五段英文，
 * 用户想专注看某一道的时候，上下全是别的题。这一页只放一道题：
 * 题目放大、答案放大、左右留白，看完点返回原路回目录（目录的展开状态和滚动位置保留，
 * 因为 navigateTo 只是压栈，题库页没被销毁）。
 *
 * 数据不走二次请求：题库页点题时把 { part, family, card, index } 放进 storage，
 * 这里直接读。后端 /topics 一次要返回 1127 条，为了看一道题再拉一遍不划算。
 */
import { computed, ref } from 'vue'
import { onLoad } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'
import type { DimensionKey, TopicCard } from '../../services/ielts-api'

const DIMENSION_LABEL: Record<DimensionKey, string> = {
  fc: '流利连贯',
  lr: '词汇',
  gra: '语法',
}

type Payload = {
  part: 1 | 2 | 3
  familyName: string
  familyEn: string
  card: TopicCard
  index: number
}

const payload = ref<Payload | null>(null)
const missing = ref(false)

onLoad(async () => {
  if (!(await guardEntry())) return
  const raw = uni.getStorageSync('topicDetail') as Payload | ''
  if (raw && typeof raw === 'object' && raw.card) {
    payload.value = raw
    uni.setNavigationBarTitle({
      title: raw.part === 2 ? 'Part 2 题卡' : `Part ${raw.part} 第 ${raw.index + 1} 题`,
    })
  } else {
    missing.value = true
  }
})

const isP2 = computed(() => payload.value?.part === 2)

const questions = computed(() => {
  const card = payload.value?.card
  if (!card) return []
  return card.questions?.length ? card.questions : card.question_text ? [card.question_text] : []
})

const currentQuestion = computed(() => {
  const p = payload.value
  if (!p) return ''
  return isP2.value ? p.card.title : questions.value[p.index] || ''
})

const currentAnswer = computed(() => {
  const p = payload.value
  if (!p) return ''
  if (isP2.value) return p.card.sample_answer || '暂无参考答案'
  return p.card.answers?.[p.index] || '暂无参考答案'
})

const cuePoints = computed(() => (isP2.value ? payload.value?.card.cue_card || [] : []))

/**
 * 同话题内翻题。
 *
 * 一道话题下挂 3-4 题，看完一题要回目录再点下一题，来回两次就把位置弄丢了。
 * 这里只在本话题的题目数组里前后走，不跨话题——跨话题要带上整个 families，
 * 而目录页的展开状态是它自己维护的，硬塞进来会让返回逻辑变复杂。
 */
const canPrev = computed(() => !!payload.value && !isP2.value && payload.value.index > 0)
const canNext = computed(() => !!payload.value && !isP2.value && payload.value.index < questions.value.length - 1)
const showPager = computed(() => !!payload.value && !isP2.value && questions.value.length > 1)

const go = (delta: number) => {
  const p = payload.value
  if (!p) return
  const next = p.index + delta
  if (next < 0 || next >= questions.value.length) return
  payload.value = { ...p, index: next }
  uni.setStorageSync('topicDetail', payload.value)
  uni.setNavigationBarTitle({ title: `Part ${p.part} 第 ${next + 1} 题` })
  uni.pageScrollTo({ scrollTop: 0, duration: 200 })
}

const back = () => {
  // 有上一页就回退，直接深链进来（无栈）时退回题库
  const pages = getCurrentPages()
  if (pages.length > 1) uni.navigateBack()
  else uni.reLaunch({ url: '/pages/topics/topics' })
}
</script>

<template>
  <view class="detail">
    <view class="back" hover-class="back--pressed" @click="back">
      <view class="back__arw">
        <view class="back__bar" />
        <view class="back__head" />
      </view>
      <text class="back__text">返回题库</text>
    </view>

    <template v-if="payload">
      <text class="crumb">{{ payload.familyName }} · {{ payload.familyEn }}</text>

      <view class="badge">
        <text class="badge__part">PART {{ payload.part }}</text>
        <text v-if="!isP2" class="badge__no">第 {{ payload.index + 1 }} 题</text>
      </view>

      <text class="question">{{ currentQuestion }}</text>

      <view v-if="isP2 && cuePoints.length" class="cue">
        <text class="label">作答要点</text>
        <text v-for="(point, i) in cuePoints" :key="i" class="cue__point">{{ point }}</text>
      </view>

      <view class="divider" />

      <text class="label">参考答案</text>
      <text class="answer">{{ currentAnswer }}</text>

      <view v-if="payload.card.challenge?.length" class="tags">
        <text v-for="tag in payload.card.challenge" :key="tag" class="tag">{{ DIMENSION_LABEL[tag] }}</text>
      </view>

      <text class="foot">参考答案仅供学习表达思路，不是唯一答案，也不代表官方雅思成绩。</text>

      <view v-if="showPager" class="pager">
        <view
          class="pager__btn"
          :class="{ 'pager__btn--off': !canPrev }"
          hover-class="pager__btn--pressed"
          @click="go(-1)"
        >
          <view class="pager__arw pager__arw--prev">
            <view class="pager__bar" />
            <view class="pager__head" />
          </view>
          <text class="pager__label">上一题</text>
        </view>
        <text class="pager__pos">{{ payload.index + 1 }} / {{ questions.length }}</text>
        <view
          class="pager__btn"
          :class="{ 'pager__btn--off': !canNext }"
          hover-class="pager__btn--pressed"
          @click="go(1)"
        >
          <text class="pager__label">下一题</text>
          <view class="pager__arw">
            <view class="pager__bar" />
            <view class="pager__head" />
          </view>
        </view>
      </view>
    </template>

    <view v-else-if="missing" class="state">
      <text class="state__text">题目不存在或已过期，请返回题库重新选择。</text>
    </view>
  </view>
</template>

<style lang="scss" scoped>
.detail {
  @include page-shell;
  /* 这一页用纯白底：长段英文在 #EAF2F7 上偏灰，纯白更像纸质题册，字也更清楚。
     page-shell 默认给的是 $bg-page，这里显式覆盖。 */
  background: $paper-000;
  /* 底部留出固定翻页条的高度，否则最后一行字会被它压住 */
  padding: $page-top $page-x calc(190rpx + env(safe-area-inset-bottom));
}

/* ---- 返回 ---- */
.back {
  display: inline-flex;
  align-items: center;
  padding: $sp-2 $sp-3 $sp-2 0;
}

.back--pressed {
  opacity: 0.55;
}

.back__arw {
  position: relative;
  width: 22rpx;
  height: 14rpx;
  transform: rotate(180deg);
  color: $cover-blue;
}

.back__bar {
  position: absolute;
  left: 0;
  top: 50%;
  width: 19rpx;
  height: 2.8rpx;
  margin-top: -1.4rpx;
  border-radius: 2rpx;
  background: currentColor;
}

.back__head {
  position: absolute;
  right: 0;
  top: 50%;
  width: 9rpx;
  height: 9rpx;
  margin-top: -4.5rpx;
  border-top: 2.8rpx solid currentColor;
  border-right: 2.8rpx solid currentColor;
  border-radius: 1rpx;
  transform: rotate(45deg);
}

.back__text {
  margin-left: $sp-3;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  color: $cover-blue;
}

/* ---- 头部信息 ---- */
.crumb {
  display: block;
  margin-top: $sp-5;
  font-family: $font-en;
  font-size: $fs-caption;
  letter-spacing: $ls-wide;
  color: $cover-text-3;
}

.badge {
  display: flex;
  align-items: center;
  margin-top: $sp-4;
}

.badge__part {
  padding: 6rpx 16rpx;
  border-radius: $r-full;
  background: $cover-blue;
  font-family: $font-en;
  font-size: $fs-label;
  font-weight: $fw-semibold;
  letter-spacing: 1rpx;
  color: $paper-000;
}

.badge__no {
  margin-left: $sp-3;
  font-family: $font-cn;
  font-size: $fs-caption;
  color: $cover-text-3;
}

/* ---- 题目：这一页的主角，放大到 h1 ---- */
.question {
  display: block;
  margin-top: $sp-5;
  font-family: $font-en;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h2;
  color: $ink-900;
}

.divider {
  height: 1rpx;
  margin: $sp-7 0 $sp-6;
  background: $paper-200;
}

/* ---- 作答要点（P2） ---- */
.cue {
  display: block;
  margin-top: $sp-5;
  padding: $sp-4 $sp-5;
  border-radius: $r-1;
  background: $cover-tint-blue;
}

.cue__point {
  display: block;
  margin-top: $sp-2;
  font-family: $font-en;
  font-size: $fs-body-sm;
  line-height: $lh-tight;
  color: $ink-900;
}

/* ---- 答案：比列表页大两档 ---- */
.label {
  display: block;
  margin-bottom: $sp-3;
  font-family: $font-cn;
  font-size: $fs-label;
  font-weight: $fw-medium;
  letter-spacing: $ls-wide;
  /* 纯白底上不用亮蓝，降到深灰蓝：区块标签不该抢题目的注意力 */
  color: $cover-text-2;
}

.answer {
  display: block;
  font-family: $font-en;
  font-size: $fs-h3;
  line-height: $lh-body;
  color: $ink-900;
}

.tags {
  display: flex;
  flex-wrap: wrap;
  margin-top: $sp-6;
}

.tag {
  margin: 0 $sp-2 $sp-2 0;
  padding: 4rpx 14rpx;
  border-radius: $r-full;
  background: $paper-100;
  font-family: $font-cn;
  font-size: $fs-label;
  color: $cover-text-2;
}

.foot {
  display: block;
  margin-top: $sp-9;
  padding-top: $sp-5;
  border-top: 1rpx solid $paper-200;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $cover-text-3;
}

/* ---- 底部翻页条：固定，不随内容滚走 ---- */
.pager {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: $sp-3 $page-x calc($sp-3 + env(safe-area-inset-bottom));
  background: $paper-000;
  border-top: 1rpx solid $paper-200;
}

.pager__btn {
  display: flex;
  align-items: center;
  padding: $sp-3 $sp-4;
  border: 1rpx solid $paper-300;
  border-radius: $r-full;
  /* 白底 + 淡灰描边：纯白页面上实心浅蓝会浮起来，描边保留点按范围又不抢眼 */
  background: $paper-000;
}

.pager__btn--pressed {
  opacity: 0.6;
}

.pager__btn--off {
  opacity: 0.35;
}

.pager__label {
  margin: 0 $sp-2;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  color: $cover-blue;
}

.pager__pos {
  font-family: $font-en;
  font-size: $fs-caption;
  letter-spacing: 1rpx;
  color: $cover-text-3;
}

.pager__arw {
  position: relative;
  width: 18rpx;
  height: 12rpx;
  color: $cover-blue;
}

.pager__arw--prev {
  transform: rotate(180deg);
}

.pager__bar {
  position: absolute;
  left: 0;
  top: 50%;
  width: 15rpx;
  height: 2.6rpx;
  margin-top: -1.3rpx;
  border-radius: 2rpx;
  background: currentColor;
}

.pager__head {
  position: absolute;
  right: 0;
  top: 50%;
  width: 8rpx;
  height: 8rpx;
  margin-top: -4rpx;
  border-top: 2.6rpx solid currentColor;
  border-right: 2.6rpx solid currentColor;
  border-radius: 1rpx;
  transform: rotate(45deg);
}

/* ---- 空态 ---- */
.state {
  display: block;
  margin-top: $sp-9;
  padding: $sp-7 $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.state__text {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body;
  line-height: $lh-body;
  color: $cover-text-2;
}
</style>
