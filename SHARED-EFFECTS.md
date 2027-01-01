# 參數化效果模板

模板描述可重用的操作，卡牌綁定只填數字、篩選條件與使用限制。先前 10 組帶有固定數字的共用設定，已合併為 3 個共用抽牌家族；另有補手、區域選卡、附能與道具處理，統一由 8 類執行模板表示。文字辨識規則與卡牌印刷版本數另計。

## 模板與參數

| 模板 | 主要參數 |
|---|---|
| `shared-draw` 抽牌 | 抽 N 張；或依獎賞條件切換抽牌數、依指定標記寶可夢數乘以 N |
| `shared-discard-draw` 棄牌後抽牌 | 選棄 N 張／棄其餘全部手牌，抽 M 張 |
| `shared-shuffle-draw` 洗手抽牌 | 洗回其餘手牌後抽 N 張；條件成立時可改抽 M 張 |
| `shared-draw-until` 補手 | 抽至手牌 H 張，計算時排除正在使用的訓練家卡 |
| `select_cards` 區域選卡 | 來源區域、查看上方 K 張、最多選 N 張、卡牌種類／屬性／規則框篩選、各進化階段上限 |
| `attach_energy_then_draw` 附能抽牌 | 指定能量種類，附 A 張到來源／己方寶可夢，再抽 N 張 |
| `attach_energy_then_heal` 附能回血 | 指定能量種類，附 A 張到來源／己方寶可夢，再恢復 H HP |
| `discard_tools_before_damage` 傷害前丟棄道具 | 目前已支援防守寶可夢的道具；此模板由原生對戰使用 |

抽牌條件的門檻、比較方式與替代張數也由參數提供。例如對手剩餘獎賞小於等於 T 張時，將原本的 N 張改為 M 張。先攻首回合例外、戰鬥場限定、上回合昏厥條件、同名特性共用限制存於獨立的 `usage` 設定。

## 同一模板，不同卡牌資料

N的索羅亞克ex的特性：

```json
{
  "template": "shared-discard-draw",
  "scope": "ability",
  "parameters": {"discard_mode": "choose", "discard_count": 1, "draw_count": 2},
  "usage": {}
}
```

火箭隊的多邊獸Ｚ使用同一模板，只改為 `discard_count: 2`、`draw_count: 1`。丹瑜同樣使用此家族，但設為 `discard_mode: "all"`、`draw_count: 5`，並在 `usage` 設定先攻首回合例外。

水蓮的照顧：

```json
{
  "template": "select_cards",
  "scope": "trainer",
  "parameters": {
    "source": "discard",
    "max_count": 3,
    "filters": [
      {"kind": "pokemon", "has_rule_box": false},
      {"kind": "basic_energy"}
    ]
  }
}
```

能量回收使用相同家族，選取上限為 2、篩選僅保留基本能量。捕蟲組合則設定來源為 `deck_top`、查看 7 張、最多選 2 張，並指定草寶可夢或基本草能量。小光以進化階段清單及各階段上限表示。

## 實際使用的檔案

- `config/effect_template_families.json`：唯一的通用執行模板及參數型別、範圍、預設值。
- `config/shared_card_effects.json`：共用效果的卡牌綁定與參數，目前保留原 67 個繁中印刷綁定。
- `config/grass_effect_templates.json`：既有區域效果／附能特性的參數化綁定。
- `config/native_effect_templates.json`：原生招式道具處理的參數化綁定。
- `src/effect_templates.py`、`full_engine/effect_templates.ts`：兩套引擎採用相同的封閉參數替換規格。
- `src/effect_compiler.py`：完整卡文辨識與數字擷取。可完整辨識的訓練家抽牌、棄牌抽牌與補手卡，匯入後自動填入參數；未辨識的附加條件不會被忽略。

舊的 `duel_effect_templates.json` 是原型引擎的文字辨識／組合指令，原本已使用捕捉值作為參數，繼續保留。它不是每張實卡各建一個模板。

## 結算與限制

原機率、策略與互動路徑繼續使用同一套實體卡移動與隨機節點。多張棄牌或附能須先選擇實際卡牌；抽牌不會偷看隱藏牌庫。棄掉關鍵卡不等於成功使用。數量不足、無效參數及缺少條件會拒絕操作或保持未知。

主版本仍為 3.7，規則修訂識別已更新。完整招式、傷害與對手回應尚未全面納入原機率分析；通用模板的存在也不代表所有 H／I／J 卡文已完成辨識。既有非模板卡牌執行器仍保留，未將未支援效果標成完整支援。
