import { Car } from 'lucide-react'
import { useState } from 'react'

const KIA = 'https://www.kia.com/content/dam/kwp/kr/ko/vehicles/represent'
const HYUNDAI = 'https://www.hyundai.com/contents/repn-car/side-45'
const GENESIS = 'https://dams.hyundai-autoever.com/v1/openapi/hmg-presigned-url'
const GENESIS_STATIC = 'https://dams.static-genesis.com/v1/openapi/meta/contents/public'
const KGM = 'https://www.kg-mobility.com/attached/contents/display/image'
const CHEVROLET = 'https://www.chevrolet.co.kr/content/dam/chevrolet/as/kr/ko/index/primary-nav/01-images'

// 제조사 공식 사이트의 대표 이미지. 차종은 자유 입력이라 모델명에 키워드가 들어 있는지로 찾는다.
const OFFICIAL_IMAGES: [keyword: string, url: string][] = [
  ['카니발', `${KIA}/krkp328/carnival_s_isg.png`],
  ['K8', `${KIA}/krgl333/k8_s_byg.png`],
  ['K5', `${KIA}/krdl308/k5_s_c7s.png`],
  ['쏘렌토', `${KIA}/krmq326/sorento_s_bn4.png`],
  ['EV6', `${KIA}/krcv324/ev6_s_swp.png`],
  ['아이오닉 5', `${HYUNDAI}/ioniq5-27my-45side.png`],
  ['그랜저', `${HYUNDAI}/grandeur-27fl-45side.png`],
  ['코나', `${HYUNDAI}/kona-27my-45side.png`],
  ['스타리아', `${HYUNDAI}/staria-26pe-45side.png`],
  ['투싼', `${HYUNDAI}/tucson-27fc-45side.png`],
  ['아반떼', `${HYUNDAI}/avante-27fc-45side.png`],
  ['싼타페', `${HYUNDAI}/santafe-27fl-45side.png`],
  ['쏘나타', `${HYUNDAI}/sonata-the-edge-27my-45side.png`],
  ['포터', `${HYUNDAI}/porter2-26my-45side.png`],
  ['GV80', `${GENESIS}/50534b313031303030303030303030303138393434/thumbnail/genesis-gv80-27my-side-view-model-thumbnail.png`],
  ['G90', `${GENESIS}/50534b313031303030303030303030303130363031/genesis-g90-side-view-model-thumbnail.png`],
  ['G80', `${GENESIS_STATIC}/WSH101000000000000131/thumbnail/genesis-g80-28my-standard-side-view-model-thumbnail.png`],
  ['토레스', `${KGM}/200000100010001/20260520113013237_Igg58Z.png`],
  ['트레일블레이저', `${CHEVROLET}/trailblazer-profile-bottom-left.png`],
]

function officialImageOf(model: string) {
  const name = model.replace(/\s+/g, ' ').toUpperCase()
  return OFFICIAL_IMAGES.find(([keyword]) => name.includes(keyword.toUpperCase()))?.[1] ?? null
}

/** 3:2 칸 안에 원본 비율 그대로 맞춘다. 이미지가 없거나 불러오지 못하면 아이콘을 보인다. */
export function VehicleImage({ model }: { model: string }) {
  const url = officialImageOf(model)
  const [failed, setFailed] = useState<string | null>(null)
  const shown = url && failed !== url ? url : null

  return (
    <section className="glass flex aspect-[3/2] items-center justify-center overflow-hidden p-4">
      {shown
        ? <img src={shown} alt={model} referrerPolicy="no-referrer" onError={() => setFailed(shown)} className="h-full w-full object-contain" />
        : <Car size={56} strokeWidth={1.25} className="text-muted" aria-label={model} />}
    </section>
  )
}
