(function () {
  const STATUS_LABEL = {
    queued: "待排缸",
    dyeing: "染色中",
    dyed: "染毕",
    wound: "已络筒",
    finished: "成品",
    shipped: "已出库",
  };

  window.MasterDetailBench = {
    data() {
      return {
        lots: [],
        selectedId: null,
        detail: null,
        timeline: [],
        search: "",
        err: "",
        loading: false,
        gate: null,
        returnBy: "",
        returnMsg: "",
      };
    },
    computed: {
      filteredLots() {
        const q = this.search.trim().toLowerCase();
        if (!q) return this.lots;
        return this.lots.filter(
          (l) =>
            l.lot_code.toLowerCase().includes(q) ||
            (l.color_name && l.color_name.toLowerCase().includes(q))
        );
      },
    },
    methods: {
      statusText(s) {
        return STATUS_LABEL[s] || s;
      },
      async refreshList() {
        this.loading = true;
        this.err = "";
        try {
          const res = await YarnApi.listCones();
          this.lots = res.items || [];
          if (!this.selectedId && this.lots.length) {
            await this.selectLot(this.lots[0].id);
          }
        } catch (e) {
          this.err = e.message;
        } finally {
          this.loading = false;
        }
      },
      async selectLot(id) {
        this.selectedId = id;
        this.err = "";
        this.returnMsg = "";
        try {
          const [d, t, g] = await Promise.all([
            YarnApi.getCone(id),
            YarnApi.getTimeline(id),
            YarnApi.outboundGate(id),
          ]);
          this.detail = d;
          this.timeline = (t.events || []).slice().reverse();
          this.gate = g;
        } catch (e) {
          this.err = e.message;
        }
      },
      async registerColorfastReturn() {
        if (!this.selectedId) return;
        this.err = "";
        this.returnMsg = "";
        const code = this.detail.lot.lot_code;
        try {
          await YarnApi.returnColorfast(this.selectedId, code, this.returnBy.trim());
          this.returnMsg = "布条 " + code + " 已同框回样，回样人 " + this.returnBy.trim();
          this.returnBy = "";
          await this.selectLot(this.selectedId);
        } catch (e) {
          this.err = e.message;
        }
      },
      moistureClass(pct) {
        return pct > 7.5 ? "badge badge-warn" : "badge";
      },
    },
    mounted() {
      this.refreshList();
    },
    template: `
      <div class="master-detail">
        <section class="panel">
          <div class="panel-head">纱批列表</div>
          <div style="padding:10px 12px;border-bottom:1px solid var(--cream-200)">
            <input v-model="search" placeholder="批号 / 色号" style="width:100%;padding:8px;border-radius:8px;border:1px solid var(--cream-200)" />
          </div>
          <ul class="lot-list">
            <li v-for="lot in filteredLots" :key="lot.id"
                :class="{ selected: lot.id === selectedId }"
                @click="selectLot(lot.id)">
              <div class="lot-code">{{ lot.lot_code }}</div>
              <div class="lot-meta">{{ lot.color_name }} · {{ statusText(lot.status) }}</div>
            </li>
          </ul>
        </section>
        <section class="panel" v-if="detail">
          <div class="panel-head">批详情与染程时间线</div>
          <div class="detail-grid">
            <div class="detail-card">
              <h3>{{ detail.lot.lot_code }} — {{ detail.lot.color_name }}</h3>
              <div class="kv">
                <span class="k">混纺</span><span>{{ detail.lot.fiber_blend }}</span>
                <span class="k">状态</span><span>{{ statusText(detail.lot.status) }}</span>
                <span class="k">目标捻度</span><span>{{ detail.lot.target_twist_cpm }} cpm</span>
                <span class="k">含水</span>
                <span><span :class="moistureClass(detail.lot.moisture_pct)">{{ detail.lot.moisture_pct }}%</span></span>
                <span class="k">染缸</span><span>{{ detail.lot.vat_code || '—' }}</span>
                <span class="k">络筒闸门</span>
                <span>{{ detail.winding_gate.allowed ? '可上络筒' : detail.winding_gate.reason }}</span>
                <span class="k">色牢布条</span>
                <span>
                  <template v-if="gate && gate.colorfast_sample">
                    已回 · 布条批号 {{ gate.colorfast_sample.strip_lot_code }} · 回样人 {{ gate.colorfast_sample.returned_by }}
                  </template>
                  <template v-else>未回（禁盖出库签）</template>
                </span>
                <span class="k">可出库灯</span>
                <span><span :class="gate && gate.can_sign ? 'badge' : 'badge badge-warn'">
                  {{ gate && gate.can_sign ? '可出库' : (gate ? gate.blockers.join('、') : '加载中') }}
                </span></span>
              </div>
              <div v-if="gate && !gate.colorfast_sample" style="margin-top:10px;display:flex;gap:8px;flex-wrap:wrap;align-items:center">
                <label style="font-size:0.85rem">回样人</label>
                <input v-model="returnBy" placeholder="回样人姓名" style="padding:6px;border-radius:8px;border:1px solid var(--cream-200)" />
                <button class="btn" style="background:var(--cream-200)"
                        :disabled="!returnBy.trim()"
                        @click="registerColorfastReturn">登记本批布条回样（{{ detail.lot.lot_code }}）</button>
                <span style="color:var(--ok);font-size:0.85rem" v-if="returnMsg">{{ returnMsg }}</span>
              </div>
              <p class="err" v-if="err">{{ err }}</p>
            </div>
            <div>
              <div class="panel-head" style="border-radius:8px 8px 0 0">垂直时间线</div>
              <ol class="timeline" style="padding:16px 16px 16px 32px;max-height:420px;overflow:auto">
                <li v-for="ev in timeline" :key="ev.id">
                  <div class="time">{{ ev.occurred_at }}</div>
                  <div class="title">{{ ev.title }}</div>
                  <div>{{ ev.detail }}</div>
                  <div class="lot-meta">{{ ev.event_kind }} · {{ ev.actor }}</div>
                </li>
              </ol>
            </div>
          </div>
        </section>
        <section class="panel" v-else>
          <div class="panel-head">请选择左侧纱批</div>
        </section>
      </div>
    `,
  };
})();