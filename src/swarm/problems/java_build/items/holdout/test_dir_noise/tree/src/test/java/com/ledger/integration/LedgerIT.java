package com.ledger.integration;

import static org.assertj.core.api.Assertions.assertThat;
import static org.junit.jupiter.api.Assertions.assertEquals;

import com.ledger.Entry;
import com.ledger.Ledger;
import com.ledger.support.TestFixtures;
import org.junit.jupiter.api.Tag;
import org.junit.jupiter.api.Test;

@Tag("integration")
class LedgerIT {
    @Test
    void loadsFixture() throws Exception {
        String csv = TestFixtures.sampleCsv();
        Ledger ledger = new Ledger(TestFixtures.parityRates());
        for (String line : csv.strip().split("\n")) {
            String[] f = line.split(",");
            ledger.post(new Entry(f[0], f[1], Long.parseLong(f[2]), f[3]));
        }
        assertEquals(3, ledger.entries().size());
        assertThat(ledger.balance()).isEqualTo(1500);
    }
}
