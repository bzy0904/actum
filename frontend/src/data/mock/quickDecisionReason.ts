/**
 * 快速决定的朋友式理由（Mock 阶段）。
 *
 * 约束：
 * 1. 理由只围绕已经产生的随机结果展开，不能改变或反转结果；
 * 2. 风格像朋友在旁边劝两句：口语化、生活化、简短（20–50 个汉字）；
 * 3. 不做长篇分析，不出现成本收益、风险报告或下一步建议。
 *
 * 真 AI 接入后，本文件作为兜底模板保留。
 */
import type { QuickOutcome, QuickOutcomeCategory, QuickOutcomeKind } from '../../types/quickDecision'

export interface QuickReasonOptions {
  /** 随机源，返回 [0, 1)；注入后便于测试 */
  random?: () => number
}

/** 理由长度约定（汉字数），供测试和后续校验复用 */
export const QUICK_REASON_MIN_LENGTH = 20
export const QUICK_REASON_MAX_LENGTH = 50

/**
 * 模板库：按动作类别与结果方向分组。
 * `{action}` 会被替换为结果对应的动作短语（如「去健身房」），使理由更贴合问题。
 * yesno 类别没有具体动作，使用通用句子。
 */
export const QUICK_REASON_BANK: Record<
  QuickOutcomeCategory,
  Record<QuickOutcomeKind, readonly string[]>
> = {
  go: {
    yes: [
      '去吧，趁现在还有劲儿，{action}这事拖久了只会更不想动。',
      '别纠结了，{action}走一趟，回来你会发现心情轻松不少。',
      '想那么多干嘛，{action}就是了，动起来反而没想象中难。',
    ],
    no: [
      '{action}这事儿，先放一放吧，不差这一两天，别把自己逼太紧。',
      '身体和心情都没准备好，就先别去，硬撑一趟回来只会更累。',
      '先歇一天，明天再去也一样，别为了一次计划跟自己较劲。',
    ],
  },
  buy: {
    yes: [
      '喜欢就买，{action}能让你开心好一阵子，钱花在开心上不亏。',
      '钱是赚来花的，你惦记这么久，说明它对你挺重要，那就买。',
      '别犹豫了，{action}这点小钱换来的开心，比攒着更实在。',
    ],
    no: [
      '{action}先放购物车里躺两天，过几天还惦记，再说买不买。',
      '不是真的需要就先别买，省下的钱会让你更踏实。',
      '先别急着下单，等一周还惦记着再买，那时候也不迟。',
    ],
  },
  eat: {
    yes: [
      '想吃就吃，{action}这一顿花不了多少钱，开心比什么都重要。',
      '别为难自己，先好好吃这一顿，减肥的事留到明天再说。',
      '饿着更难受，{action}吧，吃饱了才有劲儿处理别的事。',
    ],
    no: [
      '先别急着吃，喝口水缓十分钟，真饿了再吃也不迟。',
      '这一顿先省了吧，胃和钱包都会谢谢你，明天再吃一样香。',
      '不是真饿就先不吃，很多时候只是嘴馋，忍一会儿就过去了。',
    ],
  },
  signup: {
    yes: [
      '报吧，{action}这种机会错过就没了，先占个位，剩下的再说。',
      '你都惦记这么久了，就别犹豫，报了名才有开始的机会。',
      '想学就报，{action}也不是什么大事，别等热情凉了再后悔。',
    ],
    no: [
      '先别报名，问问自己是不是三分钟热度，想清楚再交钱。',
      '{action}这事不急，等手头的事理顺了再考虑也不晚。',
      '报名之前先算算时间，顾不过来就先别报，别给自己添乱。',
    ],
  },
  do: {
    yes: [
      '那就去做，{action}先迈出第一步，后面就没那么难了。',
      '别想太多，先动起来，做完你会庆幸自己没继续拖。',
      '既然想了这么久，{action}就认真试一次，做不成也不亏。',
    ],
    no: [
      '先别勉强自己，{action}这事等状态好一点再做也不迟。',
      '今天先放过自己，硬做出来的效果也不会好，明天再来。',
      '不是非做不可就先缓缓，把自己照顾好，比完成计划重要。',
    ],
  },
  choice: {
    yes: [
      '那就选「{action}」吧，你问出这句话的时候，心里其实已经有答案了。',
      '选「{action}」吧，纠结这么久，不如先按心里更想要的那个来。',
      '那就「{action}」吧，别让两个选项继续消耗你，先走一条看看。',
    ],
    no: [
      '那就选「{action}」吧，另一个先放一放，不急着一次都想清楚。',
      '这次先「{action}」吧，你纠结的其实不是选哪个，是舍不得另一个。',
      '选「{action}」也没问题，很多答案要走过才知道，不必现在就定死。',
    ],
  },
  yesno: {
    yes: [
      '那就去试试吧，犹豫这么久，答案其实已经在你心里了。',
      '既然开口问了，说明你想要，那就选「是」，别给自己留遗憾。',
      '选「是」吧，有些事做了才知道值不值，试过总比空想强。',
    ],
    no: [
      '这次就算了吧，不是非做不可的事，先把自己照顾好。',
      '选「否」也没关系，你的感受比一个决定重要得多，别勉强自己。',
      '先别急着点头，缓一缓，很多事过几天自然就有答案了。',
    ],
  },
}

/**
 * 生成一句与结果方向一致的朋友式理由。
 * 理由只读取 outcome 的类别与方向，不会修改或反转结果。
 */
export function mockQuickReason(
  outcome: QuickOutcome,
  options: QuickReasonOptions = {},
): string {
  const random = options.random ?? Math.random
  const pool = QUICK_REASON_BANK[outcome.category][outcome.kind]
  const index = Math.min(pool.length - 1, Math.floor(random() * pool.length))
  return pool[index].replace('{action}', outcome.action ?? '')
}
