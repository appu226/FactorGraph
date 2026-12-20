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

#include <blif_solve_lib/log.h>
#include <blif_solve_lib/clo.hpp>
#include "cnf_sax_parser.h"
#include <fstream>
extern "C" {
    #include <kissat/src/kissat.h>
    #include <kissat/src/eliminate.h>
    #include <kissat/src/dump.h>
}
#include <cstdlib>
#include <memory>
#include <stdexcept>
#include <set>
#include <string>
#include <unordered_set>
#include <vector>

struct CommandLineOptions {
    std::string inputFile;
    std::string outputFile;
    std::string verbosity;
    static CommandLineOptions parse(int argc, char const * const * const argv);
};

int get_kissat_verbosity();


class KissatWrapper: public jan_24::ICnfSaxParser
{
    public:
    KissatWrapper();
    ~KissatWrapper();

    void parseComment(const std::string& line) override { }
    void parsePHeader(const std::string& line, int numVars, int numClauses) override;
    void parseQuantifierLine(const std::string& line, char quantifier, const std::vector<int> & literalsTerminatedWithZero) override;
    void parseClause(const std::string& line, const std::vector<int> & literalsTerminatedWithZero) override;

    void dumpToFile(const std::string& fileName);

    struct kissat* solver;
    int numVars;
    std::vector<int> quantifiedVars;

    KissatWrapper(const KissatWrapper&) = delete;
};


int main(int argc, char const * const * const argv)
{
    auto clo = CommandLineOptions::parse(argc, argv);
    blif_solve_log(INFO, "Starting kissat_preprocess.");

    KissatWrapper kw;
    auto solver = kw.solver;
    kissat_set_option(solver, "verbose", get_kissat_verbosity());
    {
        std::ifstream fin(clo.inputFile);
        kw.parse(fin);
    }

    auto kissat_result = kissat_eliminate_variables(kw.solver, kw.quantifiedVars.data(), kw.quantifiedVars.size());
    blif_solve_log(DEBUG, "kissat_preprocess result: " << kissat_result);

    blif_solve_log(DEBUG, "Writing to " << clo.outputFile);
    
    if (kissat_result == 20) {
        // Formula is unsatisfiable, write an unsatisfiable CNF (empty clause)
        std::ofstream fout(clo.outputFile);
        fout << "p cnf " << kw.numVars << " 1\n";
        fout << "0\n";
        blif_solve_log(INFO, "kissat_preprocess determined formula is unsatisfiable.");
    } else {
        kw.dumpToFile(clo.outputFile);
    }

    blif_solve_log(INFO, "Finished kissat_preprocess.");
    return 0;

}












CommandLineOptions CommandLineOptions::parse(int argc, char const * const * const argv)
{
    using blif_solve::CommandLineOption;


    auto inputFile = std::make_shared<CommandLineOption<std::string> >(
        "--inputFile", "Path to input noUnary QDimacs file.",
        true, std::optional<std::string>()
    );
    auto outputFile = std::make_shared<CommandLineOption<std::string> >(
        "--outputFile", "Path to final QDimacs file.",
        true, std::optional<std::string>()
    );
    auto verbosity = std::make_shared<CommandLineOption<std::string> >(
        "--verbosity",
        "Log verbosity (QUIET/ERROR/WARNING/INFO/DEBUG, defualt ERROR)",
        false, "ERROR"
    );

    blif_solve::parse({ verbosity, inputFile, outputFile }, argc, argv);
    blif_solve::setVerbosity(blif_solve::parseVerbosity(verbosity->value.value()));

    return CommandLineOptions {
        inputFile->value.value(),
        outputFile->value.value(),
        verbosity->value.value()
    };
}






int get_kissat_verbosity()
{
    auto v = blif_solve::getVerbosity();
    switch (v) {
        case blif_solve::QUIET:
            return 0;
        case blif_solve::ERROR:
            return 0;
        case blif_solve::WARNING:
            return 0;
        case blif_solve::INFO:
            return 1;
        case blif_solve::DEBUG:
            return 3;
    }
    return 3;
}






KissatWrapper::KissatWrapper() : solver(kissat_init()) { }

KissatWrapper::~KissatWrapper()
{
    kissat_release(solver);
}

void KissatWrapper::parsePHeader(const std::string&, int parsedNumVars, int parsedNumClauses)
{
    blif_solve_log(INFO, "kissat_preprocess processing problem with " << parsedNumVars << " total variables and " << parsedNumClauses << " clauses.");
    numVars = parsedNumVars;
}

void KissatWrapper::parseQuantifierLine(const std::string&, char quantifier, const std::vector<int> & literalsTerminatedWithZero)
{
    if (quantifier == 'e')
    {
        blif_solve_log(INFO, "kissat_preprocess processing problem with " << (literalsTerminatedWithZero.size() - 1) << " quantified variables.");
        quantifiedVars = literalsTerminatedWithZero;
        quantifiedVars.pop_back();
    }
}

void KissatWrapper::parseClause(const std::string&, const std::vector<int> & literalsTerminatedWithZero)
{
    for (auto lit: literalsTerminatedWithZero)
        kissat_add(solver, lit);
}

void KissatWrapper::dumpToFile(const std::string& fileName)
{
    unsigned int result_size = 0;
    // kissat_dump_cnf returns malloc-ed memory, so release it with free()
    std::unique_ptr<int, void(*)(void*)> cnf_array(kissat_dump_cnf(solver, &result_size), std::free);
    if (!cnf_array)
        throw std::runtime_error("kissat_dump_cnf failed to allocate memory");

    // split the dump into clauses
    // unit clauses on quantified variables are dropped: kissat has already
    // substituted their value everywhere, so ∃x (x ∧ ψ) = ψ, and keeping the
    // unit would wrongly make x look like a remaining quantified variable.
    std::unordered_set<int> quantifiedVarSet(quantifiedVars.cbegin(), quantifiedVars.cend());
    std::vector<std::vector<int> > clauses;
    std::vector<int> current;
    for (unsigned int i = 0; i < result_size; ++i)
    {
        int lit = cnf_array.get()[i];
        if (lit != 0)
        {
            current.push_back(lit);
            continue;
        }
        if (current.size() == 1 && quantifiedVarSet.count(std::abs(current[0])) > 0)
        {
            blif_solve_log(DEBUG, "kissat_preprocess dropping unit clause on quantified var " << current[0]);
        }
        else
        {
            clauses.push_back(current);
        }
        current.clear();
    }

    std::unordered_set<int> remainingVars;
    for (auto const& clause: clauses)
        for (auto lit: clause)
            remainingVars.insert(std::abs(lit));
    int newNumClauses = static_cast<int>(clauses.size());

    std::set<int> newExistentiallyQuantifiedVars;
    for (auto qv: quantifiedVars)
        if (remainingVars.count(qv) > 0)
            newExistentiallyQuantifiedVars.insert(qv);
    std::vector<int> newUniversallyQuantifiedVars;
    for (int v = 1; v <= numVars; ++v)
        if (newExistentiallyQuantifiedVars.count(v) == 0)
            newUniversallyQuantifiedVars.push_back(v);

    std::ofstream fout(fileName);
    fout << "p cnf " << numVars << ' ' << newNumClauses << "\n";
    blif_solve_log(INFO, "kissat_preprocess writing results with " << numVars << " total vars, " << newExistentiallyQuantifiedVars.size() << " quantified variables, and " << newNumClauses << " clauses");
    if (newUniversallyQuantifiedVars.size() > 0)
    {
        fout << "a ";
        for (auto uv: newUniversallyQuantifiedVars)
            fout << uv << ' ';
        fout << "0\n";
    }

    if (newExistentiallyQuantifiedVars.size() > 0)
    {
        fout << "e ";
        for (auto ev: newExistentiallyQuantifiedVars)
            fout << ev << ' ';
        fout << "0\n";
    }

    for (auto const& clause: clauses)
    {
        for (auto lit: clause)
            fout << lit << ' ';
        fout << "0\n";
    }
    fout << std::endl;
    
}