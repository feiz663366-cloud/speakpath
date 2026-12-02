<script setup lang="ts">
/**
 * 题库 · 按话题族浏览，点一张 cue card 直接开练。
 *
 * 为什么需要这一页：只给「开始练习」一个按钮，用户每次都被推一道题，
 * 想练「人物类」就只能碰运气。雅思备考是**有靶子**的——考场上抽到的话题族不由自己决定，
 * 但备考时应该按族扫一遍。所以题库是补「练什么」这个缺口，不是装饰。
 *
 * 数据全部来自 /ielts/topics（2026-12-02 起要求已激活：题库属训练内容，未激活只能看首页）：
 * 让第一次进来的人和审核员都能看到产品里有什么内容，
 * 否则会被判「功能不完整」驳回。
 */
import { computed, ref } from 'vue'
import { onShow } from '@dcloudio/uni-app'
import { guardEntry } from '../../services/activation-guard'
import { ieltsApi, type DimensionKey, type TopicFamily } from '../../services/ielts-api'

const DIMENSION_LABEL: Record<DimensionKey, string> = {
  fc: '流利连贯',
  lr: '词汇',
  gra: '语法',
}

const loading = ref(true)
const errorText = ref('')
const families = ref<TopicFamily[]>([])
const prepSec = ref(60)
const speakSec = ref(120)

const totalCards = computed(() =>
  families.value.reduce((sum, family) => sum + family.part2_count, 0),
)

const load = async () => {
  loading.value = true
  errorText.value = ''
  try {
    const data = await ieltsApi.topics()
    families.value = data.families || []
    prepSec.value = data.prep_sec || 60
    speakSec.value = data.speak_sec || 120
  } catch (error) {
    errorText.value = (error as Error).message || '题库加载失败，请检查网络'
    families.value = []
  } finally {
    loading.value = false
  }
}

/** 点卡片直接进考场，带上 script 参数就是练这道题 */
const startCard = (scriptId: string) => {
  uni.navigateTo({ url: `/pages/exam/exam?mode=drill_p2&script=${encodeURIComponent(scriptId)}` })
}

const retry = () => void load()

onShow(async () => {
  if (!(await guardEntry())) return
  void load()
})
</script>

<template>
  <view class="topics">
    <view class="intro">
      <text class="intro__label">PART 2 · CUE CARD</text>
      <text class="intro__title">题库</text>
      <text class="intro__body">
        共 {{ totalCards || '—' }} 道长独白题，分 {{ families.length || '—' }} 个话题族。
        每题 {{ Math.round(prepSec / 60) }} 分钟准备，{{ Math.round(speakSec / 60) }} 分钟作答。
      </text>
    </view>

    <view v-if="loading" class="state">
      <text class="state__text">正在加载题库…</text>
    </view>

    <view v-else-if="errorText" class="state">
      <text class="state__text">{{ errorText }}</text>
      <view class="state__action" hover-class="state__action--pressed" @click="retry">
        <text class="state__link">重试</text>
      </view>
    </view>

    <view v-else-if="!families.length" class="state">
      <text class="state__text">题库暂时为空。</text>
    </view>

    <template v-else>
      <view v-for="family in families" :key="family.key" class="group">
        <view class="group__head">
          <text class="group__cn">{{ family.name_cn }}</text>
          <text class="group__en">{{ family.name_en }}</text>
        </view>

        <view
          v-for="card in family.part2"
          :key="card.id"
          class="card"
          hover-class="card--pressed"
          :hover-stay-time="80"
          @click="startCard(card.id)"
        >
          <text class="card__title">{{ card.title }}</text>
          <view class="card__foot">
            <view class="tags">
              <text v-for="tag in card.challenge" :key="tag" class="tag">
                {{ DIMENSION_LABEL[tag] }}
              </text>
            </view>
            <view class="card__chevron" />
          </view>
        </view>
      </view>
    </template>

    <text class="foot">题目与真实考试话题族一致，但不会与你的考试题目重合。</text>
  </view>
</template>

<style lang="scss" scoped>
.topics {
  @include page-shell;
  padding: $page-top $page-x 120rpx;
}

/* ---- 页头 ---- */
.intro {
  display: block;
  margin-bottom: $sp-6;
}

.intro__label {
  display: block;
  @include label;
}

.intro__title {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-h1;
  font-weight: $fw-semibold;
  line-height: $lh-h1;
  letter-spacing: $ls-wide;
  color: $ink-900;
}

.intro__body {
  display: block;
  margin-top: $sp-3;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

/* ---- 状态位 ---- */
.state {
  display: block;
  padding: $sp-7 $sp-6;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.state__text {
  display: block;
  font-family: $font-cn;
  font-size: $fs-body-sm;
  line-height: $lh-body;
  color: $ink-600;
}

.state__action {
  margin-top: $sp-4;
}

.state__link {
  font-family: $font-cn;
  font-size: $fs-caption;
  font-weight: $fw-semibold;
  color: $ink-900;
  text-decoration: underline;
  text-underline-offset: 6rpx;
  text-decoration-thickness: 1px;
}

.state__action--pressed {
  opacity: 0.6;
}

/* ---- 话题族 ---- */
.group {
  display: block;
  margin-bottom: $sp-7;
}

.group__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: $sp-3;
}

.group__cn {
  font-family: $font-cn;
  font-size: $fs-h3;
  font-weight: $fw-semibold;
  color: $ink-900;
}

.group__en {
  @include meta;
}

/* ---- 题卡 ---- */
.card {
  display: block;
  margin-bottom: $sp-4;
  padding: $sp-5 $sp-5 $sp-4;
  background: $paper-000;
  border-radius: $r-0;
  box-shadow: $shadow-card;
}

.card--pressed {
  background: $paper-050;
}

.card__title {
  display: block;
  font-family: $font-en;
  font-size: $fs-body-sm;
  font-weight: $fw-medium;
  line-height: $lh-tight;
  color: $ink-900;
}

.card__foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: $sp-4;
}

.tags {
  display: flex;
  flex-wrap: wrap;
}

.tag {
  margin-right: $sp-2;
  padding: 4rpx 12rpx;
  background: $paper-100;
  border-radius: $r-1;
  font-family: $font-cn;
  font-size: $fs-label;
  color: $ink-600;
}

.card__chevron {
  flex-shrink: 0;
  width: 14rpx;
  height: 14rpx;
  border-right: 1px solid $paper-400;
  border-bottom: 1px solid $paper-400;
  transform: rotate(-45deg); /* 只有右+下描边、-45° 才是 V 形 */
}

/* ---- 页脚 ---- */
.foot {
  display: block;
  margin-top: $sp-8;
  font-family: $font-cn;
  font-size: $fs-caption;
  line-height: $lh-tight;
  color: $ink-500;
}
</style>
