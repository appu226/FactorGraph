/*

Copyright 2024 Parakram Majumdar

Permission is hereby granted, free of charge, to any person obtaining a copy of
this software and associated documentation files (the "Software"), to deal in
the Software without restriction, including without limitation the rights to
use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies
of the Software, and to permit persons to whom the Software is furnished to do
so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.

*/

// remove_unaries
//
// Simplifies a QDimacs file using its unit clauses:
//   - clauses satisfied by a unit are removed,
//   - literals falsified by a unit are removed from their clauses,
//   - unit clauses on existentially quantified variables (innermost 'e' block)
//     are dropped, since ∃x (x ∧ ψ) = ψ[x := 1],
//   - unit clauses on all other (free) variables are KEPT, because they
//     are part of the result,
//   - duplicate clauses are written only once,
//   - conflicting units (x and -x), or a clause whose literals are all
//     falsified by the units, produce the empty clause (UNSAT).

#include <blif_solve_lib/log.h>
#include <blif_solve_lib/clo.hpp>
#include "cnf_sax_parser.h"
#include <fstream>
#include <memory>
#include <set>
#include <stdexcept>
#include <unordered_set>
#include <vector>


// Pass 1: collect unit clauses and the innermost existential variables
class UnaryCollector: public jan_24::ICnfSaxParser
{
    public:
    void parseComment(const std::string&) override { }
    void parsePHeader(const std::string&, int, int) override { }
    void parseQuantifierLine(const std::string& line, char quantifier, const std::vector<int> & literalsTerminatedWithZero) override;
    void parseClause(const std::string& line, const std::vector<int> & literalsTerminatedWithZero) override;

    std::unordered_set<int> unaries;
    std::unordered_set<int> existentialVars;
    std::vector<int> freeUnaries;    // units on non-existential variables, in input order
    bool conflict = false;           // true if both x and -x are units
    bool ignoreQuantifierLines = false; // true if existentialVars came from elsewhere
};


// Pass 2: compute the simplified, de-duplicated clauses (used for the header count)
class ClauseCounter: public jan_24::ICnfSaxParser
{
    public:
    using LiteralSetRef = std::unordered_set<int> const &;
    explicit ClauseCounter(LiteralSetRef v_unaries) : unaries(v_unaries), clauses() { }
    void parseComment(const std::string&) override { }
    void parsePHeader(const std::string&, int, int) override { }
    void parseQuantifierLine(const std::string&, char, const std::vector<int> &) override { }
    void parseClause(const std::string& line, const std::vector<int> & literalsTerminatedWithZero) override;
    size_t getNumClauses() const { return clauses.size(); }
    bool foundFalsifiedClause = false;

    private:
    LiteralSetRef unaries;
    std::set<std::set<int> > clauses;
};


// Pass 3: write the result
class ResultWriter: public jan_24::ICnfSaxParser
{
    public:
    using LiteralSetRef = std::unordered_set<int> const &;
    ResultWriter(LiteralSetRef unaries, std::vector<int> const& freeUnaries, bool conflict, size_t numClauses, const std::string& outputFileName);
    void parseComment(const std::string& line) override;
    void parsePHeader(const std::string& line, int numVars, int numClauses) override;
    void parseQuantifierLine(const std::string& line, char quantifier, const std::vector<int> & literalsTerminatedWithZero) override;
    void parseClause(const std::string& line, const std::vector<int> & literalsTerminatedWithZero) override;
    // writes free units (or the empty clause on conflict); call after parsing,
    // in case the input had no clause that triggered it
    void writePrefixClausesOnce();

    private:

    LiteralSetRef m_unaries;
    std::vector<int> const& m_freeUnaries;
    bool m_conflict;
    size_t m_numClauses;
    bool m_prefixWritten;
    std::set<std::set<int> > m_clauses;
    std::ofstream m_fout;
};


struct CommandLineOptions {
    std::string inputFile;
    std::string outputFile;
    std::string existentialsFrom; // optional: file whose innermost 'e' line defines the existential vars
    blif_solve::Verbosity verbosity;
    static CommandLineOptions parse(int argc, char const * const * const argv);
};


// Result of applying the units to a clause
enum class Simplified { Satisfied, Remaining, Falsified };

// Applies the units to a clause.
// Satisfied: some literal is true (this includes the unit clauses themselves).
// Falsified: every literal is false, i.e. the formula is UNSAT.
// Remaining: 'result' holds the literals that are still unassigned.
static Simplified simplifyClause(std::unordered_set<int> const& unaries,
                                 std::vector<int> const& literalsTerminatedWithZero,
                                 std::vector<int>& result)
{
    result.clear();
    for (const auto l: literalsTerminatedWithZero)
    {
        if (l == 0) continue;
        if (unaries.count(l) > 0) return Simplified::Satisfied; // l is true
        if (unaries.count(-l) > 0) continue;                    // l is false, drop it
        result.push_back(l);
    }
    return result.empty() ? Simplified::Falsified : Simplified::Remaining;
}




int main(int argc, char const * const * const argv)
{
    auto clo = CommandLineOptions::parse(argc, argv);
    blif_solve::setVerbosity(clo.verbosity);
    blif_solve_log(INFO, "Starting remove_unaries on " << clo.inputFile << " to " << clo.outputFile);

    UnaryCollector uc;
    if (!clo.existentialsFrom.empty())
    {
        // BFSS drops constant variables from its quantifier lines, so the
        // existential variables must be read from the file given to BFSS.
        UnaryCollector quantifierReader;
        std::ifstream fin(clo.existentialsFrom);
        if (!fin.good())
            throw std::runtime_error("Could not read --existentialsFrom file " + clo.existentialsFrom);
        quantifierReader.parse(fin);
        uc.existentialVars = quantifierReader.existentialVars;
        uc.ignoreQuantifierLines = true;
    }
    {
        std::ifstream fin(clo.inputFile);
        uc.parse(fin);
    }
    blif_solve_log(DEBUG, "Found " << uc.unaries.size() << " unaries, " << uc.freeUnaries.size() << " of them on free variables.");
    if (uc.conflict)
        blif_solve_log(INFO, "remove_unaries found conflicting unaries, writing an unsatisfiable result.");

    size_t numClauses = 1; // just the empty clause, in case of conflict
    if (!uc.conflict)
    {
        ClauseCounter cc(uc.unaries);
        std::ifstream fin(clo.inputFile);
        cc.parse(fin);
        numClauses = cc.getNumClauses() + uc.freeUnaries.size();
        if (cc.foundFalsifiedClause)
        {
            blif_solve_log(INFO, "remove_unaries found a clause falsified by the unaries, writing an unsatisfiable result.");
            uc.conflict = true;
            numClauses = 1;
        }
    }

    ResultWriter rw(uc.unaries, uc.freeUnaries, uc.conflict, numClauses, clo.outputFile);
    {
        std::ifstream fin(clo.inputFile);
        rw.parse(fin);
    }
    rw.writePrefixClausesOnce();

    blif_solve_log(INFO, "Finished remove_unaries on " << clo.inputFile << " to " << clo.outputFile);
    return 0;
}




CommandLineOptions CommandLineOptions::parse(int argc, char const * const * const argv)
{
    using blif_solve::CommandLineOption;
    auto inputFile =
        std::make_shared<CommandLineOption<std::string> >("--inputFile", "Input QDimacs file with unaries.", true);
    auto outputFile =
        std::make_shared<CommandLineOption<std::string> >("--outputFile", "Output QDimacs file with unaries removed.", true);
    auto existentialsFrom =
        std::make_shared<CommandLineOption<std::string> >("--existentialsFrom", "Optional QDimacs file whose innermost 'e' line lists the existential variables (default: use the input file's own 'e' line)", false, std::string(""));
    auto verbosity =
        std::make_shared<CommandLineOption<std::string> >("--verbosity", "Log verbosity (QUIET/ERROR/WARNING/INFO/DEBUG, default ERROR)", false, std::string("ERROR"));
    blif_solve::parse(
        {inputFile, outputFile, existentialsFrom, verbosity},
        argc, argv
    );
    return CommandLineOptions{
        inputFile->value.value(), outputFile->value.value(), existentialsFrom->value.value(), blif_solve::parseVerbosity(verbosity->value.value())
    };
}




void UnaryCollector::parseQuantifierLine(const std::string&, char quantifier, const std::vector<int> & literalsTerminatedWithZero)
{
    if (quantifier != 'e' || ignoreQuantifierLines)
        return;
    // only the innermost (last) existential block counts
    existentialVars.clear();
    for (auto v: literalsTerminatedWithZero)
        if (v != 0)
            existentialVars.insert(std::abs(v));
}

void UnaryCollector::parseClause(
    const std::string&,
    const std::vector<int> & literalsTerminatedWithZero)
{
    if (literalsTerminatedWithZero.size() != 2 || literalsTerminatedWithZero[1] != 0)
        return;
    int unary = literalsTerminatedWithZero[0];
    if (unaries.count(-unary) > 0)
    {
        conflict = true;
        return;
    }
    if (!unaries.insert(unary).second)
        return; // duplicate unit
    if (existentialVars.count(std::abs(unary)) == 0)
        freeUnaries.push_back(unary);
}




void ClauseCounter::parseClause(const std::string&, const std::vector<int> & literalsTerminatedWithZero)
{
    std::vector<int> resultingClause;
    auto status = simplifyClause(unaries, literalsTerminatedWithZero, resultingClause);
    if (status == Simplified::Falsified)
        foundFalsifiedClause = true;
    if (status != Simplified::Remaining)
        return;
    clauses.insert(std::set<int>(resultingClause.cbegin(), resultingClause.cend()));
}




ResultWriter::ResultWriter(LiteralSetRef unaries, std::vector<int> const& freeUnaries, bool conflict, size_t numClauses, const std::string& outputFileName) :
        m_unaries(unaries),
        m_freeUnaries(freeUnaries),
        m_conflict(conflict),
        m_numClauses(numClauses),
        m_prefixWritten(false),
        m_clauses(),
        m_fout(outputFileName)
{ }

void ResultWriter::parseComment(const std::string& line)
{
    m_fout << line << '\n';
}

void ResultWriter::parsePHeader(const std::string&, int numVars, int)
{
    m_fout << "p cnf " << numVars << ' ' << m_numClauses << '\n';
    blif_solve_log(DEBUG, "Remove Unaries writing result with " << numVars << " vars and " << m_numClauses << " clauses");
}

void ResultWriter::parseQuantifierLine(const std::string& line, char, const std::vector<int> &)
{
    m_fout << line << '\n';
}

void ResultWriter::writePrefixClausesOnce()
{
    if (m_prefixWritten)
        return;
    m_prefixWritten = true;
    if (m_conflict)
    {
        m_fout << "0\n";
        return;
    }
    for (auto u: m_freeUnaries)
        m_fout << u << " 0\n";
}

void ResultWriter::parseClause(const std::string&, const std::vector<int> & literalsTerminatedWithZero)
{
    writePrefixClausesOnce();
    if (m_conflict)
        return;
    std::vector<int> resultingClauseVec;
    if (simplifyClause(m_unaries, literalsTerminatedWithZero, resultingClauseVec) != Simplified::Remaining)
        return;
    std::set<int> resultingClauseSet(resultingClauseVec.cbegin(), resultingClauseVec.cend());
    if (!m_clauses.insert(resultingClauseSet).second)
        return; // clause already written.
    for (const auto l: resultingClauseVec)
        m_fout << l << ' ';
    m_fout << "0\n";
}
