(function () {
  window.OutboundDesk = {
    data() {
      return { lots: [], slips: [], gates: {}, lotId: null, err: "", ok: "", busy: false };
    },
    computed: {
      signableLots() {
        // 只把盖签闸门放行的批放进选择框，未回样批的章不许假亮。
        return this.lots.filter((l) => {
          const g = this.gates[l.id];
          return g && g.can_sign;
        });
      },
      currentGate() {
        return this.lotId ? this.gates[this.lotId] : null;
      },
    },
    methods: {
      gateOf(lot) {
        return this.gates[lot.id] || { can_sign: false, blockers: ["闸门加载中"] };
      },
      async refresh() {
        try {
          const [c, s] = await Promise.all([YarnApi.listCones(), YarnApi.listSlips()]);
          this.lots = (c.items || []).filter(
            (l) => l.status === "finished" || l.status === "dyed" || l.status === "wound"
          );
          this.slips = s.items || [];
          // 逐批拉可出库闸门，按钮禁用态与看板灯同源，不靠前端猜布尔位。
          const gates = await Promise.all(
            this.lots.map((l) =>
              YarnApi.outboundGate(l.id).then((g) => [l.id, g]).catch(() => [
                l.id,
                { can_sign: false, blockers: ["闸门不可用"] },
              ])
            )
          );
          this.gates = Object.fromEntries(gates);
          if (this.lotId && !this.gates[this.lotId]?.can_sign) {
            this.lotId = null;
          }
        } catch (e) {
          this.err = e.message;
          if (e.message === "请先登录") this.$root.authed = false;
        }
      },
      async sign() {
        this.err = "";
        this.ok = "";
        if (!this.lotId) {
          this.err = "请选择可出库纱批";
          return;
        }
        const gate = this.gates[this.lotId];
        // 双保险：闸门不放行时前端直接拦，按钮本就禁用，这里再挡一次程序化点击。
        if (!gate || !gate.can_sign) {
          this.err = (gate.blockers || ["色牢度样未回禁盖出库签"]).join("、");
          return;
        }
        this.busy = true;
        try {
          const r = await YarnApi.signOutbound(this.lotId);
          this.ok = "出库签 " + r.slip_code + "（盖章人 " + r.actor + "）";
          this.lotId = null;
          await this.refresh();
        } catch (e) {
          this.err = e.message;
        } finally {
          this.busy = false;
        }
      },
    },
    mounted() {
      this.refresh();
    },
    template: `
      <div class="panel">
        <div class="panel-head">出库签台 · 色牢布条未回禁盖</div>
        <div style="padding:16px;display:flex;gap:12px;flex-wrap:wrap;align-items:center">
          <select v-model="lotId" style="padding:8px;border-radius:8px;min-width:260px">
            <option :value="null">选择可出库纱批（仅列闸门放行批）</option>
            <option v-for="l in signableLots" :key="l.id" :value="l.id">
              {{ l.lot_code }} · {{ l.color_name }}
            </option>
          </select>
          <button class="btn btn-primary"
                  :disabled="busy || !lotId || !(gates[lotId] && gates[lotId].can_sign)"
                  @click="sign">盖出库签</button>
          <span class="err" v-if="err">{{ err }}</span>
          <span style="color:var(--ok)" v-if="ok">{{ ok }}</span>
        </div>
        <div style="padding:0 16px 12px">
          <div class="table-wrap">
            <table class="data">
              <thead><tr><th>纱批</th><th>色牢布条（同框批号）</th><th>回样人</th><th>可出库灯</th><th>阻塞</th></tr></thead>
              <tbody>
                <tr v-for="l in lots" :key="l.id">
                  <td>{{ l.lot_code }} · {{ l.color_name }}</td>
                  <td>{{ gateOf(l).colorfast_sample ? gateOf(l).colorfast_sample.strip_lot_code : '未回' }}</td>
                  <td>{{ gateOf(l).colorfast_sample ? gateOf(l).colorfast_sample.returned_by : '—' }}</td>
                  <td>
                    <span :class="gateOf(l).can_sign ? 'badge' : 'badge badge-warn'">
                      {{ gateOf(l).can_sign ? '可出库' : '禁出' }}
                    </span>
                  </td>
                  <td>{{ (gateOf(l).blockers || []).join('、') || '—' }}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
        <div class="table-wrap">
          <table class="data">
            <thead><tr><th>签号</th><th>纱批</th><th>盖章人</th><th>捻度印</th><th>放行</th></tr></thead>
            <tbody>
              <tr v-for="s in slips" :key="s.id">
                <td>{{ s.slip_code }}</td>
                <td>{{ s.lot_id }}</td>
                <td>{{ s.signed_by || '—' }}</td>
                <td>{{ s.twist_printed ? s.twist_value : '未印' }}</td>
                <td>{{ s.released ? '是' : '否' }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    `,
  };
})();
